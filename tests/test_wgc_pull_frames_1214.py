"""WGC pull mode (player crash logs 12-13 / 12-14, still on v0.5.45).

Three "access violation" crashes, all inside the FrameArrived callback that
Windows calls on its own thread pool (copying the frame, releasing it, reading
one of its properties).  The capture no longer registers that callback: the
thread that asks for a picture takes the frame from the pool itself, copies
it and closes it, under the capture lock.
"""

from __future__ import annotations

import inspect
import sys
import threading
import time
import unittest
from unittest.mock import patch

from tests.test_wgc_stale_frame_1214 import Frame, Size, _rotypes_stub, make_capture


class TaggedFrame(Frame):
    def __init__(self, tag, content, surface, log):
        super().__init__(content, surface, log)
        self.tag = tag

    def Close(self):
        self.log.append(("close", self.tag))


class NullFrame:
    """What ok's TryGetNextFrame returns with no frame waiting: a wrapper
    around a NULL pointer (touching it raises)."""

    value = None

    @property
    def ContentSize(self):
        raise ValueError("NULL COM pointer access")

    def Close(self):
        raise ValueError("NULL COM pointer access")


class LaterPool:
    """Frames queued before the request, then one new frame each time the
    pool was found empty (the game keeps drawing)."""

    def __init__(self, log, queued, fresh):
        self.log = log
        self.frames = list(queued)
        self.fresh = list(fresh)

    def TryGetNextFrame(self):
        if self.frames:
            return self.frames.pop(0)
        if self.fresh:
            self.frames.append(self.fresh.pop(0))
        return NullFrame()

    def Recreate(self, _device, _fmt, _count, size):
        self.log.append(("recreate", size.Width, size.Height))


def pull_capture(queued=(), fresh=(), size=(1280, 720)):
    cap, log = make_capture(size)
    cap.frame_pool = LaterPool(
        log,
        [TaggedFrame(t, size, size, log) for t in queued],
        [TaggedFrame(t, size, size, log) for t in fresh],
    )
    converted = []
    original = cap.convert_dx_frame

    def convert(frame):
        converted.append((frame.tag, threading.get_ident()))
        return original(frame)

    cap.convert_dx_frame = convert
    return cap, log, converted


class WgcPullFramesTest(unittest.TestCase):
    def test_capture_used_by_the_tool_pulls_frames(self):
        from src.capture.hdr_wgc import HdrAwareWindowsGraphicsCapture

        self.assertTrue(getattr(HdrAwareWindowsGraphicsCapture, "pull_frames", False))

    def test_pull_start_registers_no_windows_callback(self):
        from src.compat import windows_graphics

        source = inspect.getsource(windows_graphics.start_or_stop_pull)
        code = "\n".join(
            line for line in source.splitlines() if not line.strip().startswith(("#", '"""'))
        )
        self.assertNotIn("add_FrameArrived(", code)
        self.assertNotIn("add_Closed(", code)
        self.assertNotIn(".delegate(", code)

    def test_old_frames_are_thrown_away_new_one_returned(self):
        from src.compat.windows_graphics import pull_frame

        cap, log, converted = pull_capture(queued=["old1", "old2"], fresh=["new"])
        with patch.dict(sys.modules, _rotypes_stub()):
            picture = pull_frame(cap, timeout=2.0)
        self.assertIsNotNone(picture)
        self.assertEqual((720, 1280, 4), picture.shape)
        self.assertEqual(["new"], [tag for tag, _ in converted])
        closes = [e[1] for e in log if isinstance(e, tuple) and e[0] == "close"]
        self.assertEqual(["old1", "old2", "new"], closes)

    def test_frames_are_copied_on_the_asking_thread(self):
        from src.compat.windows_graphics import pull_frame

        cap, _log, converted = pull_capture(fresh=["a"])
        with patch.dict(sys.modules, _rotypes_stub()):
            pull_frame(cap, timeout=2.0)
        self.assertEqual([threading.get_ident()], [tid for _, tid in converted])

    def test_no_new_frame_times_out(self):
        from src.compat.windows_graphics import pull_frame

        cap, _log, converted = pull_capture(queued=["old"])
        started = time.monotonic()
        with patch.dict(sys.modules, _rotypes_stub()):
            self.assertIsNone(pull_frame(cap, timeout=0.2))
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual([], converted)

    def test_closed_capture_stops_waiting(self):
        from src.compat.windows_graphics import pull_frame

        cap, _log, _converted = pull_capture()
        cap.frame_pool = None
        started = time.monotonic()
        self.assertIsNone(pull_frame(cap, timeout=3.0))
        self.assertLess(time.monotonic() - started, 0.5)

    def test_long_silence_restarts_capture(self):
        from src.compat import windows_graphics

        cap, _log, _converted = pull_capture()
        closed = []
        cap.close = lambda: closed.append(True)
        cap.start_or_stop = lambda *a, **k: True
        cap.last_frame_time = time.time() - 30
        cap._ok_bd2_pull_started = time.time() - 30
        with patch(
            "ok.device.capture_methods.windows_graphics.WGC_FRAME_WAIT_TIMEOUT", 0.05
        ), patch.dict(sys.modules, _rotypes_stub()):
            self.assertIsNone(windows_graphics.pull_do_get_frame(cap))
        self.assertEqual([True], closed)

        # A capture that only just started is not restarted.
        cap2, _log2, _c2 = pull_capture()
        closed2 = []
        cap2.close = lambda: closed2.append(True)
        cap2.start_or_stop = lambda *a, **k: True
        cap2._ok_bd2_pull_started = time.time()
        with patch(
            "ok.device.capture_methods.windows_graphics.WGC_FRAME_WAIT_TIMEOUT", 0.05
        ), patch.dict(sys.modules, _rotypes_stub()):
            self.assertIsNone(windows_graphics.pull_do_get_frame(cap2))
        self.assertEqual([], closed2)

    def test_do_get_frame_uses_pull_mode(self):
        from src.compat import windows_graphics

        cap, _log, _converted = pull_capture(fresh=["a"])
        cap.start_or_stop = lambda *a, **k: True
        cap.crop_image = lambda frame: frame
        cap.contexts = {}
        with patch(
            "ok.device.capture_methods.bitblt_utils.composite_hwnds",
            side_effect=lambda frame, *_a: frame,
        ), patch.dict(sys.modules, _rotypes_stub()):
            frame = cap._do_get_frame()
        self.assertIsNotNone(frame)
        self.assertEqual((720, 1280, 4), frame.shape)

    def test_size_change_while_pulling_rebuilds_after_close(self):
        from src.compat.windows_graphics import pull_frame

        cap, log, converted = pull_capture(size=(1280, 720))
        cap.frame_pool = LaterPool(
            log,
            [],
            [TaggedFrame("big", (1500, 844), (1500, 844), log) for _ in range(3)]
            + [TaggedFrame("ok", (1500, 844), (1500, 844), log)],
        )
        clock = iter([0.0, 0.0, 0.9])

        def fake_monotonic():
            return next(clock, 1.0)

        with patch("src.compat.windows_graphics.time.monotonic", side_effect=fake_monotonic), patch.dict(
            sys.modules, _rotypes_stub()
        ):
            picture = pull_frame(cap, timeout=50.0)
        self.assertIsNotNone(picture)
        self.assertEqual((844, 1500, 4), picture.shape)
        recreate = log.index(("recreate", 1500, 844))
        self.assertEqual(("close", "big"), log[recreate - 1])


if __name__ == "__main__":
    unittest.main()
