"""YES-BD2 #210 (display driver resets): what the tool holds on the graphics
card is let go in order, before the 桌面分身 closes, and after a reset."""

import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from src.compat import mica_off, windows_graphics
from src.utils import clone_desktop


class Part:
    def __init__(self, log, name, fail=False):
        self.log, self.name, self.fail = log, name, fail

    def Close(self):
        self.log.append(f"{self.name} closed")
        if self.fail:
            raise OSError("gone")

    def Release(self):
        self.log.append(f"{self.name} released")


def capture_with(log, fail=False):
    return types.SimpleNamespace(
        session=Part(log, "session", fail), frame_pool=Part(log, "pool", fail),
        cputex=Part(log, "copy"), immediatedc=Part(log, "context"),
        rtdevice=Part(log, "rt"), dxdevice=Part(log, "device"),
    )


ORDER = ["session closed", "pool closed", "copy released", "context released", "rt released", "device released"]


class OrderTest(unittest.TestCase):
    def test_session_first_device_last_each_once(self):
        for fail in (False, True):  # a dead device refuses Close(): the rest still goes
            log = []
            capture = capture_with(log, fail)
            windows_graphics.let_go_in_order(capture)
            windows_graphics.let_go_in_order(capture)
            self.assertEqual(ORDER, log)
            self.assertIsNone(capture.frame_pool)
            self.assertIsNone(capture.dxdevice)

    def test_the_tools_own_close_uses_it(self):
        log = []

        class Capture:
            def __init__(self):
                self.lock = threading.RLock()
                self.__dict__.update(vars(capture_with(log)))

            def start_or_stop(self, capture_cursor=False):
                return True

            def close(self):
                log.append(("ok close", self.frame_pool, self.session, self.dxdevice))

        windows_graphics.patch_windows_graphics_capture_class(Capture)
        Capture().close()
        self.assertEqual([*ORDER, ("ok close", None, None, None)], log)


class ResetTest(unittest.TestCase):
    def capture(self, log, error=None):
        from src.capture.hdr_wgc import HdrAwareWindowsGraphicsCapture

        capture = HdrAwareWindowsGraphicsCapture.__new__(HdrAwareWindowsGraphicsCapture)
        capture.__dict__.update(vars(capture_with(log)))
        capture.d3d11 = types.SimpleNamespace(
            ID3D11Device=lambda: Part(log, "new device"), ID3D11DeviceContext=lambda: Part(log, "new context")
        )

        def create_device():
            log.append("made")
            if error:
                raise error
            capture.rtdevice = Part(log, "new rt")

        capture.create_device = create_device
        return capture

    def test_the_dead_device_is_released_before_a_new_one_is_made(self):
        log = []
        capture = self.capture(log)
        capture._new_device()
        self.assertEqual(["context released", "rt released", "device released", "made"], log)
        self.assertEqual("new device", capture.dxdevice.name)

    def test_no_device_to_be_had_leaves_none_not_half_of_one(self):
        capture = self.capture([], OSError("still resetting"))
        with self.assertRaises(OSError):
            capture._new_device()
        self.assertIsNone(capture.dxdevice)
        self.assertIsNone(capture.immediatedc)
        self.assertIsNone(capture.convert_dx_frame(mock.Mock()))


class CloneClosingTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.closing = Path(folder.name) / "clone-closing.txt"
        self.status = Path(folder.name) / "clone-status.json"
        for name, path in (("CLOSING_FILE", self.closing), ("STATUS_FILE", self.status)):
            patch = mock.patch.object(clone_desktop, name, path)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(setattr, windows_graphics, "_session_ends_until", 0.0)

    def test_the_tool_in_the_clone_stops_before_the_sign_out(self):
        self.status.write_text("{}")
        self.closing.write_text("old")  # left from an earlier clone: not an order
        stop, log = threading.Event(), []
        with mock.patch.object(clone_desktop, "stop_own_capture", side_effect=lambda: log.append("stopped")):
            watcher = threading.Thread(target=clone_desktop.watch_closing, args=(stop, 0.01))
            watcher.start()
            try:
                end = time.monotonic() + 5
                while self.closing.exists() and time.monotonic() < end:
                    time.sleep(0.01)
                self.assertEqual([], log)
                self.assertTrue(clone_desktop.ask_capture_to_stop(wait=5))
            finally:
                stop.set()
                watcher.join(5)
        self.assertEqual(["stopped"], log)

    def test_no_tool_in_the_clone_costs_no_wait(self):
        begin = time.monotonic()
        self.assertFalse(clone_desktop.ask_capture_to_stop(wait=5))
        self.assertFalse(self.closing.exists())
        self.assertLess(time.monotonic() - begin, 1)

    def test_a_tool_that_does_not_answer_never_keeps_the_clone_open(self):
        self.status.write_text("{}")
        self.assertFalse(clone_desktop.ask_capture_to_stop(wait=0.2))
        self.assertFalse(self.closing.exists(), "no order left for the next clone")

    def test_capture_stays_off_while_the_desktop_closes_only(self):
        capture = mock.Mock()
        windows_graphics.stop_for_session_end(capture)
        capture.close.assert_called_once()
        self.assertTrue(windows_graphics.session_ending())
        later = time.monotonic() + windows_graphics.SESSION_END_SECONDS + 1
        with mock.patch.object(windows_graphics.time, "monotonic", return_value=later):
            self.assertFalse(windows_graphics.session_ending(), "a clone that did not close can go on")

    def test_pictures_asked_for_meanwhile_start_nothing_and_close_once(self):
        capture = types.SimpleNamespace(
            lock=threading.RLock(), exit_event=threading.Event(), frame_pool=object(), close=mock.Mock()
        )
        capture.close.side_effect = lambda: setattr(capture, "frame_pool", None)
        windows_graphics.stop_for_session_end(None)
        for _ in range(5):
            self.assertFalse(windows_graphics.start_or_stop_pull(capture))
        capture.close.assert_called_once()

    def test_the_viewer_uses_the_same_files_before_every_sign_out(self):
        source = clone_desktop.VIEWER_SOURCE.read_text(encoding="utf-8-sig")
        self.assertIn('"clone-closing.txt"', source)
        self.assertIn('"clone-status.json"', source)
        sign_out = source.split("static void SignOutChild", 1)[1].split("\n    }", 1)[0]
        self.assertLess(sign_out.index("StopCaptureInClone()"), sign_out.index('ProcessStartInfo("logoff"'))


class MicaTest(unittest.TestCase):
    def finish(self, build):
        calls = []
        effect = types.SimpleNamespace(
            winCompAttrData=types.SimpleNamespace(Attribute=26),  # left by the dark theme
            DwmSetWindowAttribute=lambda _h, name, value, _s: calls.append((name, value._obj.value)),
            addShadowEffect=lambda _h: calls.append("shadow"),
        )
        effect.removeBackgroundEffect = lambda _h: calls.append(("off", effect.winCompAttrData.Attribute))
        window = types.SimpleNamespace(windowEffect=effect, winId=lambda: 5)
        return mica_off.finish(window, build), calls

    def test_backdrop_accent_and_margins_all_go(self):
        self.assertEqual((True, [("off", 19), (38, 1), "shadow"]), self.finish(22621))
        self.assertEqual((True, [("off", 19), (1029, 0), "shadow"]), self.finish(22000))

    def test_windows_10_never_had_it(self):
        self.assertEqual((False, []), self.finish(19045))


if __name__ == "__main__":
    unittest.main()
