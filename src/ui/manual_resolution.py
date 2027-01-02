from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Callable

import win32api
import win32con
import win32gui
from ok.util.logger import Logger
from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QWidget

from src.ui.traditional import ui_text

logger = Logger.get_logger(__name__)

MANUAL_RESOLUTIONS: tuple[tuple[int, int], ...] = (
    (3840, 2160),
    (2560, 1440),
    (1920, 1080),
    (1600, 900),
    (1366, 768),
    (1280, 720),
)
DEFAULT_MANUAL_RESOLUTION = (1920, 1080)
RESIZE_TIMEOUT_SECONDS = 3.0
RESIZE_POLL_INTERVAL_SECONDS = 0.05
# The game keeps to the window size saved in its own settings when that size is
# not 16:9 (YES-BD2 #214, 2026-12-31: 1445x885 stayed through every resize; the
# same PC's resizes had worked the day before the game update).  It does so by
# answering Windows' "the window is about to change" message; a change that
# skips the message (SWP_NOSENDCHANGING) and takes the frame off in the same go
# is kept (2K PC, 37 of 37; with the frame on, or already off, it is not).
UNASKED_TIMEOUT_SECONDS = 1.5
UNASKED_HOLD_SECONDS = 0.6
SWP_NOSENDCHANGING = 0x0400
# Longer than both ways together.
RESIZE_UI_TIMEOUT_MS = 12000
# The game's own 全屏 mode puts the window back over the whole screen right
# after any resize (a player's 2560x1600 laptop, 2026-10-12).  Only the game's
# own setting can change that, so the message says where it is.
GAME_FULLSCREEN_MESSAGE = (
    "游戏现在是全屏，会自己撑满整个屏幕（{size}），工具改不了它的大小。"
    "请在游戏里打开 设置 → 图像 → 画面模式，改成「窗口模式」，再按「调整」。"
)
# 设置 → 图像 has three boxes 4 : 3 / 16 : 9 / 21 : 9 under 画面模式, with no
# title of their own (seen live on the 2K, 2026-12-31).  With 4 : 3 ticked no
# resize takes at all, so 「再按调整」 does not help: only the game's own option
# does (YES-BD2 #214).
GAME_ASPECT_MESSAGE = (
    "游戏守住了自己的窗口大小（{size}），工具改不了。"
    "请在游戏里打开 设置 → 图像，在「画面模式」下面勾选「16 : 9」，再试一次。"
)


def covers_monitor(hwnd: int, backend: "Win32WindowBackend | None" = None) -> bool:
    """The game window lies over its whole monitor with no title bar: the
    game's own 全屏 (or a borderless window as large as the screen).

    False when it cannot tell.  The saved-size watch leaves such a window
    alone (a player 2026-12-06 「全屏游戏打开工具会掉帧」; live 4K 12-06: the
    watch turned the fullscreen game into a window and the game put itself
    back to fullscreen 3 s later, two hitches).
    """
    backend = backend or Win32WindowBackend()
    try:
        if not hwnd or not backend.is_window(hwnd):
            return False
        if backend.get_style(hwnd) & win32con.WS_CAPTION:
            return False
        rect = tuple(int(value) for value in backend.get_window_rect(hwnd))
        bounds = tuple(int(value) for value in backend.get_monitor_bounds(hwnd))
    except Exception:
        return False
    if len(rect) != 4 or rect[2] <= rect[0] or rect[3] <= rect[1]:
        return False
    return rect == bounds


def fills_monitor(hwnd: int, backend: "Win32WindowBackend | None" = None) -> bool:
    """The game's picture area is as large as its whole monitor.

    False when it cannot tell.
    """
    backend = backend or Win32WindowBackend()
    try:
        if not hwnd or not backend.is_window(hwnd):
            return False
        width, height = (int(value) for value in backend.get_client_size(hwnd))
        left, top, right, bottom = (int(value) for value in backend.get_monitor_bounds(hwnd))
    except Exception:
        return False
    return width > 0 and height > 0 and (width, height) == (right - left, bottom - top)


def _text(template: str, size: tuple[int, int]) -> str:
    """A message with a size in it, in the tool's language."""
    return ui_text(template).format(size=format_resolution(size))


class ManualResolutionError(RuntimeError):
    pass


@dataclass(frozen=True)
class WindowResizeResult:
    width: int
    height: int
    changed: bool
    # How the window was before the change, so a run can put it back when it
    # ends (player 2026-11-27: 「开自动会自己把窗口变成全屏」).
    hwnd: int = field(default=0, compare=False)
    original_style: int | None = field(default=None, compare=False)
    original_rect: tuple[int, int, int, int] | None = field(default=None, compare=False)
    original_placement: tuple | None = field(default=None, compare=False)
    # Where the change put the window: a window the player moved since keeps
    # its new place when it is put back (Leo 2026-12-04 「如果視窗化 拖動遊戲呢」).
    set_rect: tuple[int, int, int, int] | None = field(default=None, compare=False)
    # No title bar now: the screen has no room for a framed window this size,
    # so the game covers the whole screen like the game's own 全屏.
    borderless: bool = field(default=False, compare=False)


class Win32WindowBackend:
    """Small Win32 boundary kept injectable for deterministic tests."""

    @staticmethod
    def is_window(hwnd: int) -> bool:
        return bool(win32gui.IsWindow(hwnd))

    @staticmethod
    def is_minimized(hwnd: int) -> bool:
        return bool(win32gui.IsIconic(hwnd))

    @staticmethod
    def is_maximized(hwnd: int) -> bool:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        is_zoomed = user32.IsZoomed
        is_zoomed.argtypes = (wintypes.HWND,)
        is_zoomed.restype = wintypes.BOOL
        return bool(is_zoomed(hwnd))

    @staticmethod
    def restore(hwnd: int) -> None:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)

    @staticmethod
    def get_window_placement(hwnd: int) -> tuple:
        return tuple(win32gui.GetWindowPlacement(hwnd))

    @staticmethod
    def set_window_placement(hwnd: int, placement: tuple) -> None:
        win32gui.SetWindowPlacement(hwnd, placement)

    @staticmethod
    def get_style(hwnd: int) -> int:
        return int(win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE))

    @staticmethod
    def set_style(hwnd: int, style: int) -> None:
        win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, style)

    @staticmethod
    def get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
        return tuple(int(value) for value in win32gui.GetWindowRect(hwnd))

    @staticmethod
    def get_client_size(hwnd: int) -> tuple[int, int]:
        left, top, right, bottom = win32gui.GetClientRect(hwnd)
        return int(right - left), int(bottom - top)

    @staticmethod
    def _get_monitor_info(hwnd: int) -> dict:
        monitor = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
        return win32api.GetMonitorInfo(monitor)

    @classmethod
    def get_monitor_area(cls, hwnd: int) -> tuple[int, int, int, int]:
        return tuple(int(value) for value in cls._get_monitor_info(hwnd)["Work"])

    @classmethod
    def get_monitor_bounds(cls, hwnd: int) -> tuple[int, int, int, int]:
        return tuple(int(value) for value in cls._get_monitor_info(hwnd)["Monitor"])

    @staticmethod
    def get_frame_size(hwnd: int, style: int, target: tuple[int, int]) -> tuple[int, int]:
        ex_style = int(win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE))
        has_menu = bool(win32gui.GetMenu(hwnd))
        rect = wintypes.RECT(0, 0, target[0], target[1])
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        adjust_for_dpi = getattr(user32, "AdjustWindowRectExForDpi", None)
        if adjust_for_dpi is not None:
            adjust_for_dpi.argtypes = (
                ctypes.POINTER(wintypes.RECT),
                wintypes.DWORD,
                wintypes.BOOL,
                wintypes.DWORD,
                wintypes.UINT,
            )
            adjust_for_dpi.restype = wintypes.BOOL
            get_dpi_for_window = user32.GetDpiForWindow
            get_dpi_for_window.argtypes = (wintypes.HWND,)
            get_dpi_for_window.restype = wintypes.UINT
            dpi = int(get_dpi_for_window(hwnd) or 96)
            adjusted = adjust_for_dpi(
                ctypes.byref(rect),
                style & 0xFFFFFFFF,
                has_menu,
                ex_style & 0xFFFFFFFF,
                dpi,
            )
        else:
            adjust = user32.AdjustWindowRectEx
            adjust.argtypes = (
                ctypes.POINTER(wintypes.RECT),
                wintypes.DWORD,
                wintypes.BOOL,
                wintypes.DWORD,
            )
            adjust.restype = wintypes.BOOL
            adjusted = adjust(
                ctypes.byref(rect),
                style & 0xFFFFFFFF,
                has_menu,
                ex_style & 0xFFFFFFFF,
            )
        if not adjusted:
            raise ctypes.WinError(ctypes.get_last_error())
        return (
            int(rect.right - rect.left - target[0]),
            int(rect.bottom - rect.top - target[1]),
        )

    @staticmethod
    def set_window_pos(
        hwnd: int,
        rect: tuple[int, int, int, int],
        *,
        frame_changed: bool,
        ask_game: bool = True,
    ) -> None:
        left, top, right, bottom = rect
        flags = win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW
        if frame_changed:
            flags |= win32con.SWP_FRAMECHANGED
        if not ask_game:
            flags |= SWP_NOSENDCHANGING
        win32gui.SetWindowPos(
            hwnd,
            0,
            left,
            top,
            right - left,
            bottom - top,
            flags,
        )


_STATE_BITS = win32con.WS_MAXIMIZE | win32con.WS_MINIMIZE


def format_resolution(resolution: tuple[int, int]) -> str:
    return f"{resolution[0]} × {resolution[1]}"


def ensure_resolution_change_safe(executor: object | None) -> None:
    if executor is None:
        return
    current_task = getattr(executor, "current_task", None)
    if current_task is not None and not bool(getattr(executor, "paused", False)):
        raise ManualResolutionError("任务正在运行，请先暂停任务再调整分辨率。")


def _check_cancelled(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise ManualResolutionError("调整已取消。")


def _target_outer_rect(
    target: tuple[int, int],
    frame_size: tuple[int, int],
    monitor_area: tuple[int, int, int, int],
    anchor: tuple[int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Where the resized window goes.  ``anchor``, the window's top-left
    corner before: it stays there, pushed only as far as needed to fit on the
    monitor (a player 2026-12-04 「我主要是想移动一下窗口到左边，自动改了分辨率
    窗口弹到中间了」).  Without one (a maximised window), the monitor's middle."""
    target_outer_width = target[0] + frame_size[0]
    target_outer_height = target[1] + frame_size[1]
    monitor_left, monitor_top, monitor_right, monitor_bottom = monitor_area
    monitor_width = monitor_right - monitor_left
    monitor_height = monitor_bottom - monitor_top
    if target_outer_width > monitor_width or target_outer_height > monitor_height:
        raise ManualResolutionError(_text("当前显示器无法容纳 {size} 游戏客户区。", target))

    if anchor is None:
        left = monitor_left + (monitor_width - target_outer_width) // 2
        top = monitor_top + (monitor_height - target_outer_height) // 2
    else:
        left = min(max(int(anchor[0]), monitor_left), monitor_right - target_outer_width)
        top = min(max(int(anchor[1]), monitor_top), monitor_bottom - target_outer_height)
    return left, top, left + target_outer_width, top + target_outer_height


def _plan_resize(
    backend: Win32WindowBackend,
    hwnd: int,
    target: tuple[int, int],
    original_style: int,
    anchor: tuple[int, int] | None = None,
) -> tuple[int, tuple[int, int, int, int]]:
    windowed_style = _windowed_style(original_style)
    borderless_style = _borderless_style(original_style)
    work_area = backend.get_monitor_area(hwnd)
    monitor_bounds = backend.get_monitor_bounds(hwnd)
    attempts = (
        (windowed_style, work_area),
        (borderless_style, work_area),
        (borderless_style, monitor_bounds),
    )
    attempted: set[tuple[int, tuple[int, int, int, int]]] = set()
    last_error: ManualResolutionError | None = None
    for style, area in attempts:
        key = (style, area)
        if key in attempted:
            continue
        attempted.add(key)
        frame_size = backend.get_frame_size(hwnd, style, target)
        try:
            return style, _target_outer_rect(target, frame_size, area, anchor)
        except ManualResolutionError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    raise ManualResolutionError(_text("当前显示器无法容纳 {size} 游戏客户区。", target))


def _restore_window(
    backend: Win32WindowBackend,
    hwnd: int,
    style: int,
    rect: tuple[int, int, int, int],
    placement: tuple | None,
) -> bool:
    try:
        restored_style = style
        if placement is not None:
            restored_style &= ~(win32con.WS_MAXIMIZE | win32con.WS_MINIMIZE)
        backend.set_style(hwnd, restored_style)
        restore_rect = tuple(placement[4]) if placement is not None else rect
        backend.set_window_pos(hwnd, restore_rect, frame_changed=True)
        if placement is not None:
            backend.set_window_placement(hwnd, placement)
    except Exception as exc:
        logger.error(f"restore game window failed: {exc}", exception=exc)
        return False
    return True


def _windowed_style(style: int) -> int:
    return (style | win32con.WS_CAPTION) & ~win32con.WS_POPUP & ~_STATE_BITS


def _borderless_style(style: int) -> int:
    return (
        (style | win32con.WS_POPUP)
        & ~win32con.WS_CAPTION
        & ~win32con.WS_THICKFRAME
        & ~_STATE_BITS
    )


def _stays(
    backend: Win32WindowBackend,
    hwnd: int,
    target: tuple[int, int],
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
    cancel_event: threading.Event | None,
) -> bool:
    """The window has the target size, and still has it a moment later."""
    deadline = monotonic() + UNASKED_TIMEOUT_SECONDS
    since: float | None = None
    # As many looks as fit in the time at the poll interval, and no more.
    for _ in range(int(UNASKED_TIMEOUT_SECONDS / RESIZE_POLL_INTERVAL_SECONDS) + 2):
        _check_cancelled(cancel_event)
        now = monotonic()
        if backend.get_client_size(hwnd) != target:
            since = None
        elif since is None:
            since = now
        elif now - since >= UNASKED_HOLD_SECONDS:
            return True
        if now >= deadline:
            break
        sleep(RESIZE_POLL_INTERVAL_SECONDS)
    return False


def _resize_unasked(
    backend: Win32WindowBackend,
    hwnd: int,
    target: tuple[int, int],
    target_style: int,
    target_rect: tuple[int, int, int, int],
    original_style: int,
    original_rect: tuple[int, int, int, int],
    monotonic: Callable[[], float],
    sleep: Callable[[float], None],
    cancel_event: threading.Event | None,
) -> bool:
    """The game refused the size: set it without letting the game answer.

    The frame has to come off in the same change, so it is put on first (the
    refused try may already have taken it off).  Once the window is 16:9 the
    game takes a normal resize again, so a screen with room for the frame gets
    the framed window after all.
    """
    bare_rect = (
        target_rect[0], target_rect[1],
        target_rect[0] + target[0], target_rect[1] + target[1],
    )

    def without_frame() -> bool:
        backend.set_style(hwnd, _windowed_style(original_style))
        backend.set_window_pos(hwnd, original_rect, frame_changed=True)
        sleep(RESIZE_POLL_INTERVAL_SECONDS)
        _check_cancelled(cancel_event)
        backend.set_style(hwnd, _borderless_style(original_style))
        backend.set_window_pos(hwnd, bare_rect, frame_changed=True, ask_game=False)
        return _stays(backend, hwnd, target, monotonic, sleep, cancel_event)

    if not without_frame():
        return False
    if not target_style & win32con.WS_CAPTION:
        return True
    backend.set_style(hwnd, target_style)
    backend.set_window_pos(hwnd, target_rect, frame_changed=True)
    return _stays(backend, hwnd, target, monotonic, sleep, cancel_event) or without_frame()


def _framed_off_screen(
    backend: Win32WindowBackend, hwnd: int, style: int, rect: tuple[int, int, int, int]
) -> bool:
    """A window with a title bar that sticks out of its screen's work area:
    the title bar off the top or the taskbar over the bottom of the game."""
    if not style & win32con.WS_CAPTION:
        return False
    left, top, right, bottom = backend.get_monitor_area(hwnd)
    return rect[0] < left or rect[1] < top or rect[2] > right or rect[3] > bottom


def window_off_screen(device_manager: object, *, backend: Win32WindowBackend | None = None) -> bool:
    """The connected game window has a title bar and does not fit on its screen."""
    hwnd_window = getattr(device_manager, "hwnd_window", None)
    hwnd = int(getattr(hwnd_window, "hwnd", 0) or 0)
    backend = backend or Win32WindowBackend()
    if not hwnd or not backend.is_window(hwnd) or backend.is_minimized(hwnd):
        return False
    if backend.is_maximized(hwnd):
        return False
    return _framed_off_screen(backend, hwnd, backend.get_style(hwnd), backend.get_window_rect(hwnd))


def _half_maximised(backend: Win32WindowBackend, hwnd: int) -> bool:
    """Windows still calls the window maximised, but it was made smaller than
    its screen's work area: its captured frames are shifted (YES-BD2 #227,
    src/compat/window_unmaximize.py)."""
    if not backend.is_maximized(hwnd):
        return False
    left, top, right, bottom = backend.get_monitor_area(hwnd)
    rect = backend.get_window_rect(hwnd)
    return rect[2] - rect[0] < right - left or rect[3] - rect[1] < bottom - top


def window_half_maximised(
    device_manager: object, *, backend: Win32WindowBackend | None = None
) -> bool:
    """``_half_maximised`` for the connected game window."""
    hwnd_window = getattr(device_manager, "hwnd_window", None)
    hwnd = int(getattr(hwnd_window, "hwnd", 0) or 0)
    backend = backend or Win32WindowBackend()
    if not hwnd or not backend.is_window(hwnd) or backend.is_minimized(hwnd):
        return False
    return _half_maximised(backend, hwnd)


def resize_game_window(
    device_manager: object,
    target: tuple[int, int],
    *,
    fit_screen: bool = False,
    again: bool = False,
    executor: object | None = None,
    backend: Win32WindowBackend | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    timeout: float = RESIZE_TIMEOUT_SECONDS,
    cancel_event: threading.Event | None = None,
) -> WindowResizeResult:
    if target not in MANUAL_RESOLUTIONS:
        raise ManualResolutionError(_text("不支持的目标分辨率：{size}。", target))
    ensure_resolution_change_safe(executor)
    _check_cancelled(cancel_event)

    preferred = device_manager.get_preferred_device()
    if preferred is None or preferred.get("device") != "windows":
        raise ManualResolutionError("工具还没连上游戏窗口，请先打开游戏再试一次。")

    hwnd_window = getattr(device_manager, "hwnd_window", None)
    if hwnd_window is None:
        raise ManualResolutionError("工具还没连上游戏窗口，请先打开游戏再试一次。")

    hwnd_window.do_update_window_size()
    _check_cancelled(cancel_event)
    hwnd = int(getattr(hwnd_window, "hwnd", 0) or 0)
    backend = backend or Win32WindowBackend()
    if not hwnd or not backend.is_window(hwnd):
        raise ManualResolutionError("游戏窗口已经关掉了，请重新打开游戏再试一次。")
    if backend.is_minimized(hwnd):
        raise ManualResolutionError("游戏窗口已最小化，请先恢复窗口。")

    original_style = backend.get_style(hwnd)
    original_rect = backend.get_window_rect(hwnd)
    original_maximized = backend.is_maximized(hwnd)
    original_placement = (
        backend.get_window_placement(hwnd) if original_maximized else None
    )
    current_client_size = backend.get_client_size(hwnd)
    # ``fit_screen``: a window already this size that sticks out of the
    # screen is still placed (桌面分身, player 2026-12-05: the tool used to
    # press Alt+Enter there, which changed the game's own 画面模式).
    # A half-maximised one of this size is made a normal window (#227);
    # ``again``: set once more though it has this size (picture_check.py).
    if (
        not again
        and current_client_size == target
        and not (
            fit_screen
            and not original_maximized
            and _framed_off_screen(backend, hwnd, original_style, original_rect)
        )
        and not _half_maximised(backend, hwnd)
    ):
        return WindowResizeResult(*target, changed=False)

    target_style, target_rect = _plan_resize(
        backend,
        hwnd,
        target,
        original_style,
        # A window the player placed stays where they put it; a maximised
        # one has no place of its own and goes to the middle.
        None if original_maximized else (original_rect[0], original_rect[1]),
    )
    _check_cancelled(cancel_event)
    # Narrow the UI-to-worker race immediately before the first mutating call.
    ensure_resolution_change_safe(executor)

    try:
        if original_maximized:
            backend.restore(hwnd)
            _check_cancelled(cancel_event)
            if backend.is_maximized(hwnd):
                raise ManualResolutionError("游戏窗口无法退出最大化状态，请先手动还原窗口。")

        current_style = backend.get_style(hwnd)
        if target_style != current_style:
            backend.set_style(hwnd, target_style)
            _check_cancelled(cancel_event)
        backend.set_window_pos(hwnd, target_rect, frame_changed=True)
        _check_cancelled(cancel_event)

        def resized() -> WindowResizeResult:
            hwnd_window.do_update_window_size()
            logger.info(f"manual game resolution changed to {target[0]}x{target[1]}")
            return WindowResizeResult(
                *target,
                changed=True,
                hwnd=hwnd,
                original_style=original_style,
                original_rect=original_rect,
                original_placement=original_placement,
                set_rect=tuple(backend.get_window_rect(hwnd)),
                borderless=not backend.get_style(hwnd) & win32con.WS_CAPTION,
            )

        deadline = monotonic() + max(0.0, timeout)
        while True:
            _check_cancelled(cancel_event)
            actual = backend.get_client_size(hwnd)
            if actual == target:
                return resized()
            if monotonic() >= deadline:
                break
            sleep(RESIZE_POLL_INTERVAL_SECONDS)

        left, top, right, bottom = backend.get_monitor_bounds(hwnd)
        if actual == (right - left, bottom - top):
            raise ManualResolutionError(_text(GAME_FULLSCREEN_MESSAGE, actual))
        logger.info(f"the game kept its window at {actual[0]}x{actual[1]}; setting it unasked")
        normal_rect = original_placement[4] if original_placement is not None else original_rect
        if _resize_unasked(
            backend, hwnd, target, target_style, target_rect,
            original_style, tuple(normal_rect), monotonic, sleep, cancel_event,
        ):
            return resized()
        actual = backend.get_client_size(hwnd)
        if actual[1] and abs(actual[0] / actual[1] - 16 / 9) > 0.02:
            raise ManualResolutionError(_text(GAME_ASPECT_MESSAGE, actual))
        raise ManualResolutionError(
            _text("窗口没有稳定到目标分辨率，当前客户区为 {size}。", actual)
        )
    except Exception:
        _restore_window(
            backend,
            hwnd,
            original_style,
            original_rect,
            original_placement,
        )
        hwnd_window.do_update_window_size()
        raise


def restore_game_window(
    device_manager: object,
    result: WindowResizeResult,
    *,
    backend: Win32WindowBackend | None = None,
) -> str:
    """Put the game window back the way it was before ``result``'s change.

    "" when it was put back, else why not.  Left alone when it is no longer
    the same window (the game was closed or restarted) or no longer the size
    the change gave it (the player or the game changed it since).
    """
    if not result.changed or not result.hwnd or result.original_style is None:
        return "没有改过窗口"
    backend = backend or Win32WindowBackend()
    hwnd = result.hwnd
    if not backend.is_window(hwnd):
        return "游戏窗口已经关了"
    if backend.is_minimized(hwnd):
        return "游戏窗口最小化了"
    if backend.get_client_size(hwnd) != (result.width, result.height):
        return "窗口大小之后又被改过"
    restore_rect = result.original_rect or backend.get_window_rect(hwnd)
    now_rect = tuple(backend.get_window_rect(hwnd))
    if (
        result.original_placement is None
        and result.set_rect is not None
        and now_rect[:2] != tuple(result.set_rect[:2])
    ):
        # The player dragged the window during the run: the old size goes
        # back where it is now, pushed in only as far as the screen needs.
        width = restore_rect[2] - restore_rect[0]
        height = restore_rect[3] - restore_rect[1]
        area = backend.get_monitor_bounds(hwnd)
        left = min(max(now_rect[0], area[0]), max(area[0], area[2] - width))
        top = min(max(now_rect[1], area[1]), max(area[1], area[3] - height))
        restore_rect = (left, top, left + width, top + height)
    if not _restore_window(
        backend,
        hwnd,
        result.original_style,
        restore_rect,
        result.original_placement,
    ):
        return "放回原来的窗口时出错"
    hwnd_window = getattr(device_manager, "hwnd_window", None)
    if hwnd_window is not None and int(getattr(hwnd_window, "hwnd", 0) or 0) == hwnd:
        hwnd_window.do_update_window_size()
    logger.info(f"game window put back to {backend.get_client_size(hwnd)}")
    return ""


class _ResizeSignals(QObject):
    succeeded = Signal(object)
    failed = Signal(str)


class _ResizeJob:
    def __init__(
        self,
        device_manager: object,
        executor: object | None,
        target: tuple[int, int],
        resizer: Callable[..., WindowResizeResult],
    ):
        self.device_manager = device_manager
        self.executor = executor
        self.target = target
        self.resizer = resizer
        self.signals = _ResizeSignals()
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    @Slot()
    def run(self) -> None:
        try:
            result = self.resizer(
                self.device_manager,
                self.target,
                executor=self.executor,
                cancel_event=self.cancel_event,
            )
            _check_cancelled(self.cancel_event)
        except Exception as exc:
            self.signals.failed.emit(str(exc) or type(exc).__name__)
            return
        self.signals.succeeded.emit(result)


class ManualResolutionController(QObject):
    def __init__(
        self,
        widget: QWidget,
        *,
        resizer: Callable[..., WindowResizeResult] = resize_game_window,
    ):
        super().__init__(widget)
        self.widget = widget
        self.resizer = resizer
        self._busy = False
        self._job: _ResizeJob | None = None
        self._worker_thread: threading.Thread | None = None
        self._timed_out = False
        self._shutting_down = False
        # The running resize was started by the saved-size watch, not a press.
        self._quiet = False
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.setInterval(RESIZE_UI_TIMEOUT_MS)
        self._watchdog.timeout.connect(self._resize_timed_out)

    @property
    def busy(self) -> bool:
        """A resize is running or its system call has not returned yet."""
        return self._busy or self._job is not None

    @Slot()
    def apply_selected_resolution(self) -> None:
        self._start(self.widget.selected_resolution, quiet=False)

    def apply_saved_resolution(self, target: tuple[int, int]) -> bool:
        """Set a newly opened game window to the size the player saved.

        No pop-ups either way: the card's line says what happened.  False
        when nothing was started.
        """
        return self._start(target, quiet=True)

    def _start(self, target: tuple[int, int], *, quiet: bool) -> bool:
        if self._shutting_down or self._busy:
            return False
        if self._job is not None:
            if not quiet:
                self.widget.set_status("上一次调整仍在等待系统调用结束，请稍后重试。")
            return False

        from ok import og

        executor = getattr(og, "executor", None)
        try:
            ensure_resolution_change_safe(executor)
        except ManualResolutionError as exc:
            if not quiet:
                self._show_failure(str(exc))
            return False

        device_manager = getattr(og, "device_manager", None)
        if device_manager is None:
            if not quiet:
                self._show_failure("设备管理器尚未就绪。")
            return False

        self._busy = True
        self._quiet = quiet
        self.widget.apply_button.setEnabled(False)
        self.widget.set_status(_text("正在调整到 {size}…", target))

        job = _ResizeJob(device_manager, executor, target, self.resizer)
        job.signals.succeeded.connect(self._resize_succeeded)
        job.signals.failed.connect(self._resize_failed)
        worker = threading.Thread(
            target=job.run,
            name="ManualResolution",
            daemon=True,
        )
        self._job = job
        self._worker_thread = worker
        try:
            worker.start()
            self._watchdog.start()
        except Exception as exc:
            job.cancel()
            self._finish()
            self._show_failure(str(exc) or type(exc).__name__)
        return True

    @Slot(object)
    def _resize_succeeded(self, result: WindowResizeResult) -> None:
        if self._shutting_down:
            return
        if self._timed_out:
            self._finish()
            return
        quiet = self._quiet
        self._finish()
        size = (result.width, result.height)
        remember = getattr(self.widget, "remember_resolution", None)
        if callable(remember):
            remember(size)
        if quiet:
            logger.info(f"game window set to the saved size {size[0]}x{size[1]}")
            self.widget.set_status(_text("已按上次的选择调成 {size}", size))
            return
        suffix = ui_text("（尺寸已是目标值）") if not result.changed else ""
        self.widget.set_status(_text("当前游戏窗口：{size}", size) + suffix)
        from ok.ui.qt.util.Alert import alert_info

        alert_info(_text("游戏窗口已调整为 {size}。", size))

    @Slot(str)
    def _resize_failed(self, error: str) -> None:
        if self._shutting_down:
            return
        if self._timed_out:
            self._finish()
            return
        quiet = self._quiet
        self._finish()
        if quiet:
            logger.info(f"game window not set to the saved size: {error}")
            self.widget.set_status(
                ui_text("没能按上次的选择调整：{error}").format(error=ui_text(error))
            )
            return
        self._show_failure(error)

    @Slot()
    def _resize_timed_out(self) -> None:
        if self._job is None:
            return
        self._timed_out = True
        self._job.cancel()
        self._busy = False
        self.widget.apply_button.setEnabled(True)
        if self._quiet:
            self.widget.set_status(
                ui_text("没能按上次的选择调整：{error}").format(
                    error=ui_text("系统窗口调用超时，已停止后续步骤；请稍后重试。")
                )
            )
            return
        self._show_failure("系统窗口调用超时，已停止后续步骤；请稍后重试。")

    def _show_failure(self, error: str) -> None:
        error = ui_text(error)
        self.widget.set_status(ui_text("调整失败：{error}").format(error=error))
        from ok.ui.qt.util.Alert import alert_error

        alert_error(ui_text("手动调整分辨率失败：{error}").format(error=error))

    def _finish(self) -> None:
        if self._watchdog.isActive():
            self._watchdog.stop()
        self._busy = False
        if not self._shutting_down:
            self.widget.apply_button.setEnabled(True)
        self._job = None
        self._worker_thread = None
        self._timed_out = False
        self._quiet = False

    @Slot()
    def _shutdown(self) -> None:
        if getattr(self, "_shutting_down", True):
            return
        self._shutting_down = True
        if self._watchdog.isActive():
            self._watchdog.stop()
        job = self._job
        if job is not None:
            job.cancel()
            for signal, slot in (
                (job.signals.succeeded, self._resize_succeeded),
                (job.signals.failed, self._resize_failed),
            ):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        self._busy = False
        self._job = None
        self._worker_thread = None

