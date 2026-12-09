"""拿掉别的程序在右下角的小图示，免得强制结束后留下「殘影」（Leo 2026-12-07）。

程序被强制结束（TerminateProcess、os._exit）时来不及把自己的托盘图示拿掉，
Windows 留下一个没有主人的图示，要滑鼠移过去才消失。2K 实测 2026-12-09：
另一个程序对它的视窗送 NIM_DELETE（hWnd + uID）就能拿掉，Qt（uID 0）和
WinForms（uID 1）都行，程序还活着或已经结束都行。所以工具在强制结束启动器、
桌面分身视窗之前，先把它们的图示拿掉。

只碰编号 pid 那个程序自己的视窗，别的程序的图示不会动到。
"""

from __future__ import annotations

import sys

NIM_DELETE = 2
# Qt uses uID 0, WinForms counts from 1, tray-icon (the launcher) from 1.
MAX_UID = 20


def windows_of(pid: int, class_name: str | None = None) -> list[int]:
    """编号 pid 的所有顶层视窗（含隐藏的），可只要某个类别。"""
    if sys.platform != "win32" or not pid:
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _param):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value != pid:
            return True
        if class_name is not None:
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(handle, name, 256)
            if name.value != class_name:
                return True
        found.append(int(handle))
        return True

    user32.EnumWindows(visit, 0)
    return found


def _notify_icon_data():
    import ctypes
    from ctypes import wintypes

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", ctypes.c_byte * 16),
            ("hBalloonIcon", wintypes.HICON),
        ]

    return NOTIFYICONDATAW


def delete_icon(hwnd: int, uid: int) -> bool:
    """Shell_NotifyIcon(NIM_DELETE)；那个视窗没有这个图示时回 False，不会怎样。"""
    import ctypes

    data_type = _notify_icon_data()
    data = data_type()
    data.cbSize = ctypes.sizeof(data_type)
    data.hWnd = hwnd
    data.uID = uid
    return bool(ctypes.windll.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(data)))


def remove_tray_icons(pid: int, find=windows_of, delete=delete_icon, max_uid=MAX_UID) -> int:
    """拿掉编号 pid 那个程序在右下角的图示；回传拿掉几个。"""
    removed = 0
    try:
        windows = find(pid)
    except Exception:
        return 0
    for hwnd in windows:
        for uid in range(max_uid + 1):
            try:
                if delete(hwnd, uid):
                    removed += 1
            except Exception:
                pass
    return removed
