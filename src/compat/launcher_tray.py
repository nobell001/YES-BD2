"""关掉启动器前先把它右下角的小图示拿掉，不留「殘影」（Leo 2026-12-07）。

主视窗一出来，ok-script 就用 ``pyappify.kill_pyappify`` 强制结束启动器
（os.kill = TerminateProcess）。启动器（PyAppify，Tauri 的 tray-icon 套件）
在右下角有一个 YES-BD2 图示，被强制结束就来不及把它拿掉，Windows 留下一个
已经没有主人的图示，要滑鼠移过去才消失。每开一次工具多一个，几次之后
「显示隐藏的图示」里就有一排 YES-BD2，滑鼠一扫又一个个不见（2K 实测
2026-12-07：假图示被强制结束后留下，正常结束的不会留；工具每次打开都
强制结束启动器）。

tray-icon 的隐藏视窗（类别 ``tray_icon_app``）收到 ``WM_USER_HIDE_TRAYICON``
（6006）就自己用 NIM_DELETE 拿掉图示。这里在 ok-script 关启动器之前先送这个
讯息，再从外面对它的视窗 NIM_DELETE 补一次（``tray_ghost``，2K 实测别的程序
这样做也拿得掉），然后照原样关掉，不用改启动器。

同一个位置也补一个检查：关工具时 ok-script 会再关一次同一个编号，那时启动器
早就结束了，编号可能已经是别的程序（2K 2026-12-07 两次「存取被拒」）。编号
不是这个工具的启动器时就不关，和开工具时 ``drop_stale_launcher_pid`` 的规则
一样。
"""

from __future__ import annotations

import os

from src.compat import tray_ghost
from src.compat.launcher_env import find_install, process_exe

TRAY_CLASS = "tray_icon_app"
WM_USER_HIDE_TRAYICON = 6006
SEND_TIMEOUT_MS = 1000
SMTO_BLOCK = 0x0001
SMTO_ABORTIFHUNG = 0x0002


def _log():
    try:
        from ok import Logger

        return Logger.get_logger(__name__)
    except Exception:
        import logging

        return logging.getLogger(__name__)


def tray_windows(pid: int) -> list[int]:
    """启动器（编号 pid）右下角图示用的隐藏视窗。"""
    return tray_ghost.windows_of(pid, TRAY_CLASS)


def _send_hide(hwnd: int) -> bool:
    import ctypes
    from ctypes import wintypes

    send = ctypes.windll.user32.SendMessageTimeoutW
    send.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    send.restype = ctypes.c_size_t
    result = ctypes.c_size_t()
    return bool(
        send(
            hwnd,
            WM_USER_HIDE_TRAYICON,
            0,
            0,
            SMTO_BLOCK | SMTO_ABORTIFHUNG,
            SEND_TIMEOUT_MS,
            ctypes.byref(result),
        )
    )


def hide_tray_icon(pid: int, find=tray_windows, send=_send_hide, remove=None) -> int:
    """请启动器自己拿掉右下角图示，再从外面 NIM_DELETE 补一次；回传做到几次。"""
    done = 0
    for hwnd in find(pid):
        try:
            if send(hwnd):
                done += 1
        except Exception:
            pass
    remove = tray_ghost.remove_tray_icons if remove is None else remove
    try:
        done += remove(pid)
    except Exception:
        pass
    return done


def _same_file(first, second) -> bool:
    try:
        return os.path.samefile(first, second)
    except (OSError, ValueError, TypeError):
        return False


def is_launcher(pid: int, script_dir=None, environ=None, exe_of=process_exe) -> bool:
    """编号 pid 现在是不是这个工具的启动器（读不到就当不是）。"""
    environ = os.environ if environ is None else environ
    exe = exe_of(pid)
    if not exe:
        return False
    launchers = [environ.get("PYAPPIFY_EXECUTABLE")]
    install = find_install(script_dir) if script_dir else None
    if install is not None:
        launchers.append(install[0])
    return any(launcher and _same_file(exe, launcher) for launcher in launchers)


def install(module=None, script_dir=None, is_ours=None, hide=hide_tray_icon, log=None) -> bool:
    """包住 ``pyappify.kill_pyappify``；True 表示包好了。"""
    if module is None:
        try:
            import pyappify as module
        except Exception:
            return False
    original = getattr(module, "kill_pyappify", None)
    if original is None or getattr(original, "_tray_safe", False):
        return False
    if is_ours is None:

        def is_ours(pid):
            return is_launcher(pid, script_dir)

    log = log or _log()

    def kill_pyappify(*args, **kwargs):
        pid = getattr(module, "pid", None)
        if pid:
            if not is_ours(pid):
                log.info(f"launcher: PID {pid} is no longer the launcher, not closing it")
                module.pid = None
                return False
            try:
                hidden = hide(pid)
            except Exception as error:
                hidden = 0
                log.warning(f"launcher: could not remove its tray icon first: {error}")
            log.info(f"launcher: removed its tray icon before closing it ({hidden})")
        return original(*args, **kwargs)

    kill_pyappify._tray_safe = True
    kill_pyappify.__wrapped__ = original
    module.kill_pyappify = kill_pyappify
    if getattr(module, "kill_pyappify_exe", None) is not None:
        module.kill_pyappify_exe = lambda timeout=30, exit_event=None: kill_pyappify(
            timeout, exit_event=exit_event
        )
    return True
