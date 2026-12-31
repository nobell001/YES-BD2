"""Start the tool as Administrator, asking Windows once, before ok-script loads.

ok-script refuses to start the PC game without Administrator and shows
「PC 版需要管理员权限，请以管理员权限重新启动此应用程序！」; Leo (2026-10-03)
chose one Windows confirmation per launch instead of that dialog.  The game
itself does not need it (BrownDust II.exe and the Starter are asInvoker), but
a game started by an elevated tool runs elevated and then only an elevated
tool can send it input.

Not on the 桌面分身: nobody can answer a confirmation there, and the clone
window already starts the tool elevated.  When the user says no, the tool
starts without it as before (ok-script's dialog is the last resort).

If Windows still starts the tool in the clone without Administrator (YES-BD2
#110, 2026-12-05: a player got a confirmation inside the clone and then
nothing ran), :func:`allow_game_start_in_clone` lets it open the game anyway:
a game the tool opens runs at the tool's own level, so its input still works.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys

from src.compat.own_python import PYTHON_FLAGS

NO_ELEVATE_ENV = "OK_BD2_NO_ELEVATE"


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return True  # not Windows: nothing to do


def _in_clone() -> bool:
    try:
        from src.utils.clone_desktop import in_clone

        return in_clone()
    except Exception:
        return False


def take_clone_flag() -> bool:
    """main.py, before :func:`relaunch_as_admin`: the viewer's 「in the clone」 flag."""
    try:
        from src.utils.clone_desktop import take_clone_flag as take

        return take(sys.argv)
    except Exception:
        return False


def needs_admin() -> bool:
    """This copy would ask Windows for Administrator."""
    return not (
        sys.platform != "win32" or os.environ.get(NO_ELEVATE_ENV) or _is_admin() or _in_clone()
    )


def relaunch_as_admin() -> bool:
    """True when an elevated copy was started and this one should exit."""
    if not needs_admin():
        return False
    arguments = [*PYTHON_FLAGS, os.path.abspath(sys.argv[0]), *sys.argv[1:]]
    if getattr(sys, "frozen", False):
        arguments = sys.argv[1:]
    shell_execute = ctypes.windll.shell32.ShellExecuteW
    shell_execute.restype = ctypes.c_void_p
    result = shell_execute(
        None, "runas", sys.executable, subprocess.list2cmdline(arguments), os.getcwd(), 1
    )
    return (result or 0) > 32


_warned = {"done": False}


def allow_game_start_in_clone(start_controller=None, in_clone=None, log=None) -> None:
    """ok-script refuses to open the PC game without Administrator and asks
    for a restart (a dialog and a Windows confirmation nobody answers in the
    clone).  In the clone it opens the game anyway, at the tool's own level."""
    if start_controller is None:
        from importlib import import_module

        start_controller = import_module("ok.core.start_controller")
    original = start_controller.is_admin
    if getattr(original, "_clone_allowed", False):
        return
    in_clone = in_clone or _in_clone

    def is_admin():
        if original():
            return True
        if not in_clone():
            return False
        if not _warned["done"]:
            _warned["done"] = True
            text = (
                "clone: the tool runs without Administrator here, opening the game "
                "without it (same level as the tool, so input still works)"
            )
            if log is not None:
                log(text)
            else:
                try:
                    from ok import Logger

                    Logger.get_logger(__name__).warning(text)
                except Exception:
                    pass
        return True

    is_admin._clone_allowed = True
    start_controller.is_admin = is_admin
