"""Player crash logs 12-13 / 12-14 (v0.5.43): the tool closed without an error,
"Windows fatal exception: access violation" in stable_frame_arrived_callback,
once in hdr_wgc.convert_dx_frame (copying the mapped frame), once in the
frame's Close().  The game was stuck loading, its window 1919x1081 and
re-created again and again, so the WGC frame pool was rebuilt often.

After a frame pool is rebuilt for a bigger window, frames the pool had already
queued still arrive: their ContentSize is the new size but their picture is
the old, smaller one.  convert_dx_frame read ContentSize rows from that
picture's mapped memory, past its end.  These tests map each picture into
memory that ends at a page with no access (mprotect on Linux, VirtualProtect
on Windows), so a read past the end kills the process.  The crash checks run
in a child process for that reason: before the fix it died with SIGSEGV (the
player's access violation).
"""

from __future__ import annotations

import ctypes
import mmap
import os
import subprocess
import sys
import threading
import types
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PAGE = mmap.PAGESIZE
BGRA8 = 87  # DXGI_FORMAT_B8G8R8A8_UNORM
DEVICE_REMOVED = 0x887A0005


class Desc(ctypes.Structure):
    _fields_ = [
        ("Width", ctypes.c_uint),
        ("Height", ctypes.c_uint),
        ("Format", ctypes.c_uint),
        ("Usage", ctypes.c_uint),
        ("BindFlags", ctypes.c_uint),
        ("CPUAccessFlags", ctypes.c_uint),
        ("MiscFlags", ctypes.c_uint),
    ]


class Size:
    def __init__(self, width, height):
        self.Width = width
        self.Height = height


class Texture:
    """A GPU picture of a fixed size; its staging copy is mapped into memory
    followed by a page with no access."""

    def __init__(self, width, height, fmt=BGRA8, log=None):
        self.width, self.height, self.format = width, height, fmt
        self.log = log if log is not None else []
        self.released = False
        self.mapping = None

    def astype(self, _iface):
        return self

    def GetInterface(self, _guid):
        return self

    def GetDesc(self):
        return Desc(self.width, self.height, self.format, 0, 0, 0, 0)

    def Release(self):
        self.released = True


class GuardedMemory:
    """Pitch x height bytes that end exactly where an unreadable page starts."""

    def __init__(self, pitch, height):
        size = pitch * height
        pages = -(-size // PAGE)
        if sys.platform == "win32":
            base = _windows_guarded_pages(pages)
        else:
            self.map = mmap.mmap(-1, (pages + 1) * PAGE)
            libc = ctypes.CDLL(None, use_errno=True)
            base = ctypes.addressof(ctypes.c_char.from_buffer(self.map))
            if libc.mprotect(ctypes.c_void_p(base + pages * PAGE), PAGE, 0) != 0:
                raise OSError(ctypes.get_errno(), "mprotect")
        self.address = base + pages * PAGE - size
        ctypes.memset(self.address, 7, size)


def _windows_guarded_pages(pages):
    """``pages`` readable pages and one PAGE_NOACCESS page after them (the
    YES-BD2 Build runs these tests on Windows, where there is no libc
    mprotect).  Never freed: each scenario is its own short child process."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.VirtualAlloc.restype = ctypes.c_void_p
    kernel32.VirtualAlloc.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_ulong
    ]
    kernel32.VirtualProtect.restype = ctypes.c_int
    kernel32.VirtualProtect.argtypes = [
        ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)
    ]
    mem_commit_reserve, page_readwrite, page_noaccess = 0x3000, 0x04, 0x01
    base = kernel32.VirtualAlloc(None, (pages + 1) * PAGE, mem_commit_reserve, page_readwrite)
    if not base:
        raise ctypes.WinError(ctypes.get_last_error())
    old = ctypes.c_ulong()
    if not kernel32.VirtualProtect(
        ctypes.c_void_p(base + pages * PAGE), PAGE, page_noaccess, ctypes.byref(old)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return base


class Context:
    def __init__(self, log, fail_map=None):
        self.log = log
        self.fail_map = fail_map
        self.mapped = []

    def CopyResource(self, dst, src):
        self.log.append(("copy", (dst.width, dst.height), (src.width, src.height)))
        if (dst.width, dst.height) != (src.width, src.height):
            raise AssertionError(
                f"CopyResource between {dst.width}x{dst.height} and "
                f"{src.width}x{src.height}: D3D drops it"
            )

    def Map(self, tex, *_args):
        if self.fail_map is not None:
            raise self.fail_map
        pitch = tex.width * (8 if tex.format == 10 else 4)
        memory = GuardedMemory(pitch, tex.height)
        self.mapped.append(memory)
        return types.SimpleNamespace(pData=memory.address, RowPitch=pitch)

    def Unmap(self, *_args):
        self.log.append("unmap")


class Device:
    def __init__(self, log):
        self.log = log

    def CreateTexture2D(self, desc_ptr, _init):
        desc = desc_ptr._obj
        self.log.append(("staging", desc.Width, desc.Height))
        return Texture(desc.Width, desc.Height, desc.Format, self.log)


class Frame:
    def __init__(self, content, surface, log, fmt=BGRA8):
        self.ContentSize = Size(*content)
        self.Surface = Texture(*surface, fmt=fmt, log=log)
        self.log = log

    def Close(self):
        self.log.append("close")


class Pool:
    def __init__(self, log):
        self.frames = []
        self.log = log

    def TryGetNextFrame(self):
        return self.frames.pop(0) if self.frames else None

    def Recreate(self, _device, _fmt, _count, size):
        self.log.append(("recreate", size.Width, size.Height))


class DeviceRemoved(OSError):
    winerror = DEVICE_REMOVED


def _rotypes_stub():
    pixel = types.SimpleNamespace(R16G16B16A16Float=10, B8G8R8A8UIntNormalized=87)
    graphics = types.ModuleType("ok.rotypes.Windows.Graphics")
    graphics.SizeInt32 = Size
    directx = types.ModuleType("ok.rotypes.Windows.Graphics.DirectX")
    directx.DirectXPixelFormat = pixel
    return {
        "ok.rotypes": types.ModuleType("ok.rotypes"),
        "ok.rotypes.Windows": types.ModuleType("ok.rotypes.Windows"),
        "ok.rotypes.Windows.Graphics": graphics,
        "ok.rotypes.Windows.Graphics.DirectX": directx,
    }


def make_capture(last_size=(1500, 844), fail_map=None):
    from ok.device.capture_methods.windows_graphics import WindowsGraphicsCaptureMethod

    from src.capture.hdr_wgc import FORMAT_8BIT, HdrAwareWindowsGraphicsCapture
    from src.compat.windows_graphics import patch_windows_graphics_capture_class

    patch_windows_graphics_capture_class(WindowsGraphicsCaptureMethod)
    log = []
    cap = object.__new__(HdrAwareWindowsGraphicsCapture)
    cap.lock = threading.RLock()
    cap.exit_event = threading.Event()
    cap.frame_requested = threading.Event()
    cap.frame_event = threading.Event()
    cap.last_frame = None
    cap.last_frame_time = 0.0
    cap._hwnd_window = types.SimpleNamespace(exists=True, hwnd=1, top_hwnd=1, hwnds=[(1,)])
    cap._pixel_format = FORMAT_8BIT
    cap._hdr_lut = None
    cap._cputex_key = None
    cap._stale_surface_frames = 0
    cap._ok_bd2_pending_reset = None
    cap.cputex = None
    cap.d3d11 = types.SimpleNamespace(
        ID3D11Texture2D=types.SimpleNamespace(GUID=None),
        D3D11_USAGE_STAGING=3,
        D3D11_CPU_ACCESS_READ=0x20000,
        D3D11_MAP_READ=1,
        DXGI_ERROR_DEVICE_REMOVED=DEVICE_REMOVED,
        DXGI_ERROR_DEVICE_RESET=0x887A0007,
        ID3D11Device=lambda: Device(log),
        ID3D11DeviceContext=lambda: Context(log),
    )
    cap.IDirect3DDxgiInterfaceAccess = object
    cap.dxdevice = Device(log)
    cap.immediatedc = Context(log, fail_map)
    cap.rtdevice = None
    for part in (cap.dxdevice, cap.immediatedc):
        part.Release = lambda: log.append("old part released")
    cap.frame_pool = Pool(log)
    cap.last_size = Size(*last_size)
    cap.create_device = lambda: log.append("new device")
    return cap, log


def deliver(cap, frame):
    cap.frame_pool.frames.append(frame)
    cap.frame_requested.set()
    with patch.dict(sys.modules, _rotypes_stub()):
        cap.frame_arrived_callback()
    picture = cap.last_frame
    cap.last_frame = None
    return picture


# --- scenarios run in a child process (a read past the picture kills it) ---


def scenario_queued_small_frame_after_rebuild():
    """Pool rebuilt for 1500x844; a frame queued before still has the
    1280x720 picture but already says 1500x844."""
    cap, log = make_capture((1500, 844))
    stale = deliver(cap, Frame((1500, 844), (1280, 720), log))
    assert stale is None, f"stale frame read as {getattr(stale, 'shape', stale)}"
    good = deliver(cap, Frame((1500, 844), (1500, 844), log))
    assert good is not None and good.shape == (844, 1500, 4), getattr(good, "shape", good)
    print("ok")


def scenario_odd_window_1919x1081():
    """The player's window: 1919x1081 with a 1920x1080 picture left over."""
    cap, log = make_capture((1919, 1081))
    assert deliver(cap, Frame((1919, 1081), (1920, 1080), log)) is None
    picture = deliver(cap, Frame((1919, 1081), (1919, 1081), log))
    assert picture.shape == (1081, 1919, 4), picture.shape
    print("ok")


def scenario_staging_copy_follows_picture_size():
    """A staging copy made for one picture size is not reused for another."""
    cap, log = make_capture((1280, 720))
    assert deliver(cap, Frame((1280, 720), (1280, 720), log)).shape == (720, 1280, 4)
    cap.last_size = Size(1500, 844)  # window grew; pool rebuilt elsewhere
    picture = deliver(cap, Frame((1500, 844), (1500, 844), log))
    assert picture.shape == (844, 1500, 4), picture.shape
    print("ok")


def scenario_picture_that_stays_small_rebuilds_the_pool():
    """Three small pictures in a row are not queued leftovers: the pool is
    rebuilt at the window size, after the frame is closed."""
    cap, log = make_capture((1280, 720))
    for _ in range(3):
        assert deliver(cap, Frame((1280, 720), (1024, 576), log)) is None
    recreates = [e for e in log if isinstance(e, tuple) and e[0] == "recreate"]
    assert recreates == [("recreate", 1280, 720)], recreates
    last_close = max(i for i, e in enumerate(log) if e == "close")
    assert last_close < log.index(("recreate", 1280, 720)), log
    # One queued frame alone does not rebuild anything.
    cap2, log2 = make_capture((1280, 720))
    assert deliver(cap2, Frame((1280, 720), (1024, 576), log2)) is None
    assert deliver(cap2, Frame((1280, 720), (1280, 720), log2)) is not None
    assert not [e for e in log2 if isinstance(e, tuple) and e[0] == "recreate"], log2
    print("ok")


SCENARIOS = {
    name: fn for name, fn in globals().items() if name.startswith("scenario_")
}


class StaleWgcFrameCrashTest(unittest.TestCase):
    def run_child(self, name):
        result = subprocess.run(
            [sys.executable, os.path.abspath(__file__), name],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            0,
            result.returncode,
            f"{name}: exit {result.returncode} (the access violation: -11 on Linux, "
            f"3221225477 = 0xC0000005 on Windows)\n{result.stdout[-2000:]}{result.stderr[-3000:]}",
        )
        self.assertTrue(result.stdout.strip().endswith("ok"), result.stdout[-2000:])

    def test_queued_small_frame_after_rebuild_is_skipped(self):
        self.run_child("scenario_queued_small_frame_after_rebuild")

    def test_players_odd_window_size(self):
        self.run_child("scenario_odd_window_1919x1081")

    def test_staging_copy_follows_picture_size(self):
        self.run_child("scenario_staging_copy_follows_picture_size")

    def test_picture_that_stays_small_rebuilds_the_pool(self):
        self.run_child("scenario_picture_that_stays_small_rebuilds_the_pool")


class NoRebuildUnderOpenFrameTest(unittest.TestCase):
    """The second crash was in the frame's Close(): nothing rebuilds the pool
    or the device while a frame is open; it happens right after Close()."""

    def test_device_removed_rebuilds_after_close(self):
        cap, log = make_capture((1280, 720), fail_map=DeviceRemoved("removed"))
        self.assertIsNone(deliver(cap, Frame((1280, 720), (1280, 720), log)))
        self.assertIn("close", log)
        close_at = log.index("close")
        self.assertIn("new device", log)
        self.assertGreater(log.index("new device"), close_at)
        self.assertEqual(2, log[close_at:log.index("new device")].count("old part released"))
        self.assertEqual(("recreate", 1280, 720), log[-1])
        self.assertIsNone(cap._ok_bd2_pending_reset)

    def test_size_change_seen_in_convert_rebuilds_after_close(self):
        cap, log = make_capture((1280, 720))
        frame = Frame((1500, 844), (1500, 844), log)
        with patch.dict(sys.modules, _rotypes_stub()):
            self.assertIsNone(cap.convert_dx_frame(frame))
        self.assertNotIn(("recreate", 1500, 844), log)
        self.assertIsNotNone(cap._ok_bd2_pending_reset)
        # Next look: start_or_stop runs it with no frame open.
        from src.compat.windows_graphics import apply_pending_reset

        with patch.dict(sys.modules, _rotypes_stub()):
            self.assertTrue(apply_pending_reset(cap))
        self.assertEqual(("recreate", 1500, 844), log[-1])

    def test_resize_gate_rebuild_replaces_convert_request(self):
        cap, log = make_capture((1280, 720))
        cap._ok_bd2_pending_reset = (Size(1280, 720), False)
        clock = iter((0.0, 0.9))
        with patch("src.compat.windows_graphics.time.monotonic", side_effect=lambda: next(clock)):
            deliver(cap, Frame((1500, 844), (1500, 844), log))
            deliver(cap, Frame((1500, 844), (1500, 844), log))
        recreates = [e for e in log if isinstance(e, tuple) and e[0] == "recreate"]
        self.assertEqual([("recreate", 1500, 844)], recreates)
        self.assertIsNone(cap._ok_bd2_pending_reset)


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] in SCENARIOS:
        SCENARIOS[sys.argv[1]]()
    else:
        unittest.main()
