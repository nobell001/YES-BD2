from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
import ok
from ok.device.capture_methods import update as capture_update
from ok.util import window as ok_window
from ok.util.logger import Logger

logger = Logger.get_logger(__name__)

WGC_RESIZE_STABLE_SECONDS = 0.8
WGC_MIN_CAPTURE_SIZE = (1280, 720)
WGC_INVALID_SIZE_LOG_INTERVAL = 5.0
_WGC_PATCH_MARKER = "_ok_bd2_resize_stability_enabled"
_HWND_PATCH_MARKER = "_ok_bd2_capture_identity_enabled"


@dataclass
class ResizeStabilityGate:
    """Track one continuously changing capture size until it becomes stable."""

    delay_seconds: float = WGC_RESIZE_STABLE_SECONDS
    observed_size: tuple[int, int] | None = None
    changed_at: float = 0.0
    active: bool = False

    def observe(self, size: tuple[int, int], now: float) -> bool:
        if not self.active or size != self.observed_size:
            self.observed_size = size
            self.changed_at = now
            self.active = True
            return False
        return now - self.changed_at >= self.delay_seconds

    def defer(self, now: float) -> None:
        self.changed_at = now

    def clear(self) -> None:
        self.observed_size = None
        self.changed_at = 0.0
        self.active = False


def _windows_graphics_available() -> bool:
    if ok_window.WINDOWS_BUILD_NUMBER < ok_window.WGC_MIN_BUILD:
        return False
    try:
        from ok.rotypes.roapi import GetActivationFactory
        from ok.rotypes.Windows.Graphics.Capture import IGraphicsCaptureItemInterop

        GetActivationFactory("Windows.Graphics.Capture.GraphicsCaptureItem").astype(
            IGraphicsCaptureItemInterop
        )
        return True
    except Exception as exc:
        ok_window.logger.error(f"check WGC available failed: {exc}", exception=exc)
        return False


def _capture_size(size: object) -> tuple[int, int]:
    if isinstance(size, tuple):
        return int(size[0]), int(size[1])
    return int(getattr(size, "Width", 0)), int(getattr(size, "Height", 0))


def _valid_capture_size(size: object) -> bool:
    width, height = _capture_size(size)
    min_width, min_height = WGC_MIN_CAPTURE_SIZE
    return width >= min_width and height >= min_height


def _frame_has_visible_pixels(frame: object) -> bool:
    if not isinstance(frame, np.ndarray) or frame.size == 0:
        return False
    if frame.ndim >= 3 and frame.shape[2] >= 3:
        frame = frame[:, :, :3]
    return bool(np.any(frame))


def _capture_can_produce_visible_frame(capture: object, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    blank_frames = 0
    while time.monotonic() < deadline:
        try:
            frame = capture.get_frame()
        except Exception as exc:
            logger.warning(f"{capture.get_name()} did not produce a frame: {exc}")
            return False
        if frame is not None:
            if _frame_has_visible_pixels(frame):
                return True
            blank_frames += 1
        time.sleep(0.05)
    if blank_frames:
        logger.warning(
            f"{capture.get_name()} produced only blank frames within {timeout}s; "
            "trying the next capture method"
        )
    else:
        logger.warning(f"{capture.get_name()} did not produce a frame within {timeout}s")
    return False


def _capture_identity_signature(hwnd_window: object) -> tuple:
    """Return only identities that require a full WGC session replacement."""

    hwnds = tuple(
        hwnd_info[0] for hwnd_info in (getattr(hwnd_window, "hwnds", None) or [])
    )
    return (
        getattr(hwnd_window, "hwnd", 0),
        getattr(hwnd_window, "top_hwnd", 0),
        hwnds,
    )


def patch_hwnd_capture_target_signature(hwnd_window_class: type) -> None:
    if getattr(hwnd_window_class, _HWND_PATCH_MARKER, False):
        return
    hwnd_window_class.capture_target_signature = property(
        _capture_identity_signature
    )
    setattr(hwnd_window_class, _HWND_PATCH_MARKER, True)


def _resize_gate(capture: object) -> ResizeStabilityGate:
    gate = getattr(capture, "_ok_bd2_resize_gate", None)
    if gate is None:
        gate = ResizeStabilityGate()
        setattr(capture, "_ok_bd2_resize_gate", gate)
    return gate


def _supported_target_signature(capture: object) -> tuple | None:
    return getattr(capture, "_ok_bd2_supported_target_signature", None)


def _remember_supported_target(capture: object) -> None:
    window = getattr(capture, "hwnd_window", None)
    if window is not None:
        capture._ok_bd2_supported_target_signature = _capture_identity_signature(window)


def request_reset_after_frame(capture, size, reset_device: bool = False) -> None:
    """Ask for a frame pool (and device) rebuild once the open frame is
    closed: rebuilding under an open frame is what the frame's Close() then
    trips over."""

    pending = getattr(capture, "_ok_bd2_pending_reset", None)
    reset_device = reset_device or bool(pending and pending[1])
    capture._ok_bd2_pending_reset = (size, reset_device)


def apply_pending_reset(capture) -> bool:
    """Run a rebuild asked for by request_reset_after_frame.  Call only with
    no frame open (after Close(), under the capture lock)."""

    pending = getattr(capture, "_ok_bd2_pending_reset", None)
    if not pending:
        return False
    capture._ok_bd2_pending_reset = None
    size, reset_device = pending
    if getattr(capture, "frame_pool", None) is None:
        return False
    try:
        if reset_device:
            capture.reset_framepool(size, True)
        else:
            capture.reset_framepool(size)
    except Exception as exc:  # a frame that fails again asks again
        logger.error(f"WGC frame pool rebuild failed: {exc}", exc)
        return False
    return True


# Until when no capture may start: the 桌面分身 is being closed (YES-BD2 #210).
SESSION_END_SECONDS = 60.0
_session_ends_until = 0.0


def session_ending() -> bool:
    return time.monotonic() < _session_ends_until


def stop_for_session_end(capture) -> None:
    """The desktop this runs on is about to go away: let go of the graphics
    card now.  Measured on the 2K PC (2026-12-31): the clone's screen went
    first and the tool kept its capture on it for ~5 s, until Windows ended
    the process.  A close that did not happen leaves capture off for
    SESSION_END_SECONDS only."""

    global _session_ends_until
    _session_ends_until = time.monotonic() + SESSION_END_SECONDS
    close = getattr(capture, "close", None)
    if callable(close):
        logger.info("the desktop is closing: capture stopped first")
        close()


def let_go_in_order(capture) -> None:
    """ok-script's close() ends the frame pool before the session that still
    fills it, and the device before the texture made on it.  Microsoft's
    sample ends the session first.  What is let go here is None afterwards,
    so ok-script's own close() skips it."""

    session = getattr(capture, "session", None)
    if session is not None:
        capture.session = None
        try:
            session.Close()
        except Exception as exc:
            logger.warning(f"WGC session close failed: {exc}")
    pool = getattr(capture, "frame_pool", None)
    if pool is not None:
        capture.frame_pool = None
        try:
            pool.Close()
        except Exception as exc:
            logger.warning(f"WGC frame pool close failed: {exc}")
    for name in ("cputex", "immediatedc", "rtdevice", "dxdevice"):
        part = getattr(capture, name, None)
        if part:
            setattr(capture, name, None)
            part.Release()


def _real_frame(frame):
    """ok's TryGetNextFrame always returns a wrapper; with no frame waiting it
    wraps a NULL pointer (2K clone live test 12-14: every pull then failed
    with "NULL COM pointer access").  None for that."""

    if frame is None:
        return None
    if hasattr(frame, "value") and not frame.value:
        return None
    return frame


def process_next_frame(self, convert: bool) -> tuple[bool, object]:
    """Take one frame from the pool, convert it when ``convert``, close it,
    then run any resize/rebuild, all under the capture lock.

    Returns (a frame was taken, the converted picture or None)."""

    next_frame = None
    frame = None
    reset_size: tuple[int, int] | None = None
    close_for_invalid_size = False
    gate = _resize_gate(self)

    with self.lock:
        if self.exit_event.is_set():
            return False, None
        try:
            if self.frame_pool is not None:
                next_frame = _real_frame(self.frame_pool.TryGetNextFrame())
            if next_frame is not None:
                self.last_frame_time = time.time()

            if next_frame is not None:
                observed_size = _capture_size(next_frame.ContentSize)
                current_size = _capture_size(self.last_size)
                now = time.monotonic()

                if gate.active or observed_size != current_size:
                    stable = gate.observe(observed_size, now)
                    if stable:
                        if (
                            _valid_capture_size(observed_size)
                            or _supported_target_signature(self) is None
                        ):
                            if observed_size != current_size:
                                reset_size = observed_size
                            else:
                                gate.clear()
                        else:
                            close_for_invalid_size = True
                elif convert:
                    if _valid_capture_size(observed_size):
                        _remember_supported_target(self)
                    frame = self.convert_dx_frame(next_frame)
        except Exception as exc:
            logger.error(f"WGC frame error {exc}", exception=exc)
            return next_frame is not None, None
        finally:
            if next_frame is not None and hasattr(next_frame, "Close"):
                next_frame.Close()

        # Recreate or close only after the current frame is closed. Keeping
        # this under the same lock prevents close() from releasing D3D
        # resources in parallel with the resize operation.
        if close_for_invalid_size or reset_size is not None or gate.active:
            # Closing, or a rebuild at the new size (now or once the size
            # holds still), replaces any rebuild convert_dx_frame asked for.
            self._ok_bd2_pending_reset = None
        else:
            apply_pending_reset(self)

        if close_for_invalid_size:
            logger.info(
                "WGC closing after the established capture shrank below the "
                f"supported size: {observed_size[0]}x{observed_size[1]}"
            )
            self.close()
            return True, None

        if reset_size is not None:
            try:
                from ok.rotypes.Windows.Graphics import SizeInt32

                size = SizeInt32(*reset_size)
                self.reset_framepool(size)
                self.last_size = size
                gate.clear()
                if _valid_capture_size(reset_size):
                    _remember_supported_target(self)
                logger.info(
                    "WGC frame pool resized once after stability: "
                    f"{reset_size[0]}x{reset_size[1]}"
                )
            except Exception as exc:
                gate.defer(time.monotonic())
                logger.error(
                    f"WGC stable resize failed for {reset_size}: {exc}",
                    exception=exc,
                )

        return next_frame is not None, frame



# ---------------------------------------------------------------- pull mode
#
# Player crash logs 12-13 / 12-14 (v0.5.41-v0.5.45): "access violation" three
# times inside the FrameArrived callback - copying the frame, releasing it,
# reading one of its properties.  That callback is called by Windows on its
# own thread pool through a ctypes COM delegate.  In pull mode nothing is
# registered with Windows at all: the thread asking for a picture takes the
# newest frame from the pool itself (TryGetNextFrame), copies it and closes
# it, and the pool is created, rebuilt and closed under the same lock by the
# same callers.  No Windows thread ever runs our code or touches a frame.

WGC_PULL_INTERVAL = 0.004
# Frames left in the pool from before a request are thrown away first (they
# can be seconds old: a full pool keeps its oldest frames).
WGC_DRAIN_LIMIT = 8
WGC_PULL_RESTART_SECONDS = 10.0


def start_or_stop_pull(self, capture_cursor=False):
    """ok-script 2.0.6 WindowsGraphicsCaptureMethod.start_or_stop without
    add_FrameArrived / add_Closed (no Windows callbacks into Python)."""

    with self.lock:
        if session_ending():
            if self.frame_pool is not None:
                self.close()
            return False  # asked for a picture again and again: closed once
        if self.exit_event.is_set():
            self.close()
            return False
        if not self.hwnd_window.exists:
            self.close()
            return False

        capture_hwnd = self.get_capture_hwnd()
        if not capture_hwnd:
            logger.warning(f"start_or_stop no valid hwnd: {self.hwnd_window}")
            self.close()
            return False

        target_signature = self.hwnd_window.capture_target_signature
        if self.frame_pool is not None and self.capture_target_signature != target_signature:
            logger.info(
                f"start_or_stop WGC target changed from {self.capture_target_signature} "
                f"to {target_signature}"
            )
            self.close()

        failure_key = capture_hwnd
        if (
            self.frame_pool is None
            and self.last_start_failure_key == failure_key
            and time.time() - self.last_start_failure_time < 5
        ):
            return False

        if self.hwnd_window.exists and self.frame_pool is None:
            logger.info("start_or_stop start WGC capture (pull frames)")
            try:
                from ok.capture.windows import d3d11
                from ok.rotypes.roapi import GetActivationFactory
                from ok.rotypes.Windows.Graphics.Capture import (
                    Direct3D11CaptureFramePool,
                    IGraphicsCaptureItem,
                    IGraphicsCaptureItemInterop,
                )
                from ok.rotypes.Windows.Graphics.DirectX import DirectXPixelFormat
                from ok.rotypes.Windows.Graphics.DirectX.Direct3D11 import (
                    IDirect3DDevice,
                    IDirect3DDxgiInterfaceAccess,
                )
                from ok.util.window import WGC_NO_BORDER_MIN_BUILD, WINDOWS_BUILD_NUMBER

                self.d3d11 = d3d11
                self.IDirect3DDxgiInterfaceAccess = IDirect3DDxgiInterfaceAccess

                interop = GetActivationFactory(
                    "Windows.Graphics.Capture.GraphicsCaptureItem"
                ).astype(IGraphicsCaptureItemInterop)
                self.rtdevice = IDirect3DDevice()
                self.dxdevice = self.d3d11.ID3D11Device()
                self.immediatedc = self.d3d11.ID3D11DeviceContext()
                self.create_device()
                self.capture_hwnd = capture_hwnd
                item = interop.CreateForWindow(capture_hwnd, IGraphicsCaptureItem.GUID)
                self.item = item
                self.last_size = item.Size
                self.evtoken = None
                self.frame_pool = Direct3D11CaptureFramePool.CreateFreeThreaded(
                    self.rtdevice,
                    DirectXPixelFormat.B8G8R8A8UIntNormalized,
                    2,
                    item.Size,
                )
                self.session = self.frame_pool.CreateCaptureSession(item)
                self.session.IsCursorCaptureEnabled = capture_cursor
                if WINDOWS_BUILD_NUMBER >= WGC_NO_BORDER_MIN_BUILD:
                    self.session.IsBorderRequired = False
                self.session.StartCapture()
                self.last_start_failure_key = None
                self.capture_target_signature = target_signature
                self._ok_bd2_pull_started = time.time()
                return True
            except Exception as e:
                self.last_start_failure_key = failure_key
                self.last_start_failure_time = time.time()
                self.close()
                logger.error(f"start_or_stop failed: {self.hwnd_window}", exception=e)
                return False
        return self.hwnd_window.exists


def pull_frame(self, timeout: float = 4.0):
    """The first frame the pool gets after this call (older ones are thrown
    away), converted; None on timeout or when the capture closed."""

    deadline = time.monotonic() + timeout
    for _ in range(WGC_DRAIN_LIMIT):
        got, _picture = process_next_frame(self, False)
        if not got:
            break
    while True:
        if self.exit_event.is_set() or self.frame_pool is None:
            return None
        got, picture = process_next_frame(self, True)
        if picture is not None:
            return picture
        if time.monotonic() >= deadline:
            return None
        if not got:
            time.sleep(WGC_PULL_INTERVAL)


def start_again(capture) -> bool:
    """Start a capture that is closed; True when it runs.  ok-script only
    asks a capture that is connected() for a picture, so one closed inside
    a run stayed closed until something else started it (4K clone
    2026-12-26: 54 s without a picture, until the next click)."""

    start = getattr(capture, "start_or_stop", None)
    if not callable(start):
        return False  # not Windows Graphics Capture: it has nothing to start
    if getattr(capture, "frame_pool", None) is None:
        start()
    return getattr(capture, "frame_pool", None) is not None


def pull_do_get_frame(self):
    """ok-script's _do_get_frame for pull mode (called under get_frame_lock)."""

    from ok.device.capture_methods import bitblt
    from ok.device.capture_methods.bitblt_utils import composite_hwnds
    from ok.device.capture_methods.windows_graphics import WGC_FRAME_WAIT_TIMEOUT

    if self.exit_event.is_set():
        return None
    if not self.start_or_stop():
        return None
    frame = pull_frame(self, WGC_FRAME_WAIT_TIMEOUT)
    if frame is None:
        # No frame at all for a long time: start the capture again.
        last = max(
            float(getattr(self, "last_frame_time", 0.0) or 0.0),
            float(getattr(self, "_ok_bd2_pull_started", 0.0) or 0.0),
        )
        if self.frame_pool is not None and time.time() - last > WGC_PULL_RESTART_SECONDS:
            logger.warning("no WGC frame for 10 sec, try to restart")
            self.close()
            start_again(self)
        return None

    frame = self.crop_image(frame)
    frame = composite_hwnds(frame, self.hwnd_window, self.contexts, bitblt.render_full)
    if frame is not None:
        height, width = frame.shape[:2]
        if width <= 0 or height <= 0:
            logger.warning(f"get_frame size <=0 {width}x{height}")
            return None
    return frame


def patch_windows_graphics_capture_class(capture_class: type) -> None:
    """Patch ok-script without editing the installed dependency."""

    if getattr(capture_class, _WGC_PATCH_MARKER, False):
        return

    original_init = capture_class.__init__
    original_start_or_stop = capture_class.start_or_stop
    original_close = capture_class.close

    def stable_init(self, *args, **kwargs):
        self._ok_bd2_resize_gate = ResizeStabilityGate()
        self._ok_bd2_last_invalid_size_log = 0.0
        self._ok_bd2_supported_target_signature = None
        original_init(self, *args, **kwargs)

    def stable_start_or_stop(self, capture_cursor=False):
        window = getattr(self, "hwnd_window", None)
        if window is not None and getattr(window, "exists", False):
            size = (getattr(window, "width", 0), getattr(window, "height", 0))
            target_signature = _capture_identity_signature(window)
            supported_signature = _supported_target_signature(self)
            if supported_signature is not None and supported_signature != target_signature:
                self._ok_bd2_supported_target_signature = None
                supported_signature = None
            if supported_signature is not None and not _valid_capture_size(size):
                now = time.monotonic()
                last_log = float(
                    getattr(self, "_ok_bd2_last_invalid_size_log", 0.0)
                )
                if now - last_log >= WGC_INVALID_SIZE_LOG_INTERVAL:
                    logger.info(
                        "WGC closing because the established window is below the "
                        f"supported size: {size[0]}x{size[1]}"
                    )
                    self._ok_bd2_last_invalid_size_log = now
                self.close()
                return False
        if getattr(self, "pull_frames", False):
            return start_or_stop_pull(self, capture_cursor=capture_cursor)
        return original_start_or_stop(self, capture_cursor=capture_cursor)

    def stable_frame_arrived_callback(self, *args):
        # Only used by captures that still take frames from Windows' event
        # (not HdrAwareWindowsGraphicsCapture, which pulls them itself).
        _got, frame = process_next_frame(self, self.frame_requested.is_set())
        if frame is not None:
            with self.lock:
                self.last_frame = frame
                self.frame_requested.clear()
                self.frame_event.set()

    original_do_get_frame = getattr(capture_class, "_do_get_frame", None)

    def stable_do_get_frame(self):
        if getattr(self, "pull_frames", False):
            return pull_do_get_frame(self)
        return original_do_get_frame(self)

    def stable_close(self):
        with self.lock:
            _resize_gate(self).clear()
            let_go_in_order(self)
            return original_close(self)

    capture_class.__init__ = stable_init
    capture_class.start_or_stop = stable_start_or_stop
    capture_class.frame_arrived_callback = stable_frame_arrived_callback
    if original_do_get_frame is not None:
        capture_class._do_get_frame = stable_do_get_frame
    capture_class.close = stable_close
    setattr(capture_class, _WGC_PATCH_MARKER, True)


def enable_windows_10_wgc() -> None:
    ok.windows_graphics_available = _windows_graphics_available
    ok_window.windows_graphics_available = _windows_graphics_available
    capture_update.windows_graphics_available = _windows_graphics_available

    from ok.device.capture_methods.hwnd_window import HwndWindow
    from ok.device.capture_methods.windows_graphics import (
        WindowsGraphicsCaptureMethod,
    )

    patch_hwnd_capture_target_signature(HwndWindow)
    patch_windows_graphics_capture_class(WindowsGraphicsCaptureMethod)
    capture_update._capture_can_produce_frame = _capture_can_produce_visible_frame
