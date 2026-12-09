"""拿掉别的程序右下角的图示（2K 2026-12-09：别的程序送 NIM_DELETE 就拿得掉）。"""

import unittest

from src.compat import tray_ghost


class RemoveTrayIconsTest(unittest.TestCase):
    def test_every_window_and_uid_is_tried(self):
        tried = []

        def delete(hwnd, uid):
            tried.append((hwnd, uid))
            # Live: Qt's icon is uID 0 on its message window, WinForms uID 1.
            return (hwnd, uid) in {(11, 0), (12, 1)}

        removed = tray_ghost.remove_tray_icons(7, find=lambda pid: [11, 12], delete=delete)
        self.assertEqual(removed, 2)
        self.assertEqual(len(tried), 2 * (tray_ghost.MAX_UID + 1))
        self.assertIn((12, tray_ghost.MAX_UID), tried)

    def test_errors_never_escape(self):
        def broken_find(pid):
            raise OSError("gone")

        self.assertEqual(tray_ghost.remove_tray_icons(7, find=broken_find), 0)

        def broken_delete(hwnd, uid):
            raise OSError("no")

        self.assertEqual(
            tray_ghost.remove_tray_icons(7, find=lambda pid: [1], delete=broken_delete), 0
        )

    def test_no_windows_nothing_done(self):
        self.assertEqual(
            tray_ghost.remove_tray_icons(7, find=lambda pid: [], delete=lambda h, u: True), 0
        )

    def test_not_windows_or_no_pid_finds_nothing(self):
        self.assertEqual(tray_ghost.windows_of(0), [])
        if tray_ghost.sys.platform != "win32":
            self.assertEqual(tray_ghost.windows_of(1234), [])

    def test_struct_matches_windows_size(self):
        import ctypes

        # NOTIFYICONDATAW is 976 bytes on 64-bit Windows (WCHAR is 2 bytes there only).
        if tray_ghost.sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(tray_ghost._notify_icon_data()), 976)


if __name__ == "__main__":
    unittest.main()
