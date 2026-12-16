"""Open the official Starter the way the desktop icon does: as the signed-in
user, not as Administrator.

YES-BD2 runs as Administrator (src/compat/elevate.py), and a program it starts
runs as Administrator too.  A player (2026-12-16, screenshot via Leo) got the
Starter's own error 「棕色塵埃2Starter启动器运行失败。（WEB UI加载失败）」 every
time YES-BD2 opened the game, while the desktop icon opened it fine.  The
Starter (Neowiz PmangStarter, asInvoker) first shows
https://www.browndust2.com/launcher/index.html in an Internet Explorer control
and gives up with that message when the page does not load in time (binary
strings 「Failed to run %s Starter (WEB UI load failed).」, 「Web UI Load
timeout.」).  The tool and the icon start the same exe with the same
``browndust2:games/<id>?usn=0``; only the Administrator level differs.

So on the player's own desktop the Starter is started with the desktop
shell's (explorer's) token, like the icon.  The tool keeps Administrator, and
a tool at a higher level can still click and type into the game.  If Windows
will not start it that way the old elevated start runs, as before.

The same on the 桌面分身: the same player got the same failure there
(2026-12-16 screenshot), and the clone has its own desktop shell (taskbar).
Not when the tool itself is not Administrator (nothing to drop).
"""

from __future__ import annotations

import ctypes
import ntpath
import os

from ok import Logger

logger = Logger.get_logger(__name__)

# Set to 1 to open the Starter at the tool's own level, as before 2026-12-16.
ENV_STARTER_ELEVATED = "OK_BD2_STARTER_ELEVATED"

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_ASSIGN_PRIMARY = 0x0001
TOKEN_DUPLICATE = 0x0002
TOKEN_QUERY = 0x0008
TOKEN_ADJUST_DEFAULT = 0x0080
TOKEN_ADJUST_SESSIONID = 0x0100
SECURITY_IMPERSONATION = 2
TOKEN_PRIMARY = 1


def wanted(is_admin=None, environ=None) -> bool:
    """Open the Starter as the desktop user instead of at the tool's level."""
    environ = os.environ if environ is None else environ
    if os.name != "nt" and is_admin is None:
        return False
    if (environ.get(ENV_STARTER_ELEVATED) or "").strip() not in ("", "0"):
        return False
    try:
        if not (is_admin or _tool_is_admin)():
            return False
    except Exception:
        return False
    return True


def command_line(path: str, arguments: str | None) -> str:
    path = str(path).strip().strip('"')
    return f'"{path}" {arguments}' if arguments else f'"{path}"'


def open_as_desktop_user(path: str, arguments: str | None, cwd: str | None = None) -> bool:
    """Start ``path arguments`` with the desktop shell's token.

    True when Windows started it; False (with the reason in the log) when it
    would not, and the caller starts it the old way.
    """
    path = str(path).strip().strip('"')
    cwd = cwd or ntpath.dirname(path) or None
    try:
        why = _create_with_shell_token(path, command_line(path, arguments), cwd)
    except Exception as exc:  # a missing call on an old Windows, a ctypes error
        why = f"{type(exc).__name__}: {exc}"
    if why:
        logger.warning(f"官方启动器没能用普通身份打开（{why}），改用工具自己的身份打开")
        return False
    logger.info(f"官方启动器用普通身份打开（和桌面图示一样）：{command_line(path, arguments)}")
    return True


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("lpReserved", ctypes.c_wchar_p),
        ("lpDesktop", ctypes.c_wchar_p),
        ("lpTitle", ctypes.c_wchar_p),
        ("dwX", ctypes.c_ulong),
        ("dwY", ctypes.c_ulong),
        ("dwXSize", ctypes.c_ulong),
        ("dwYSize", ctypes.c_ulong),
        ("dwXCountChars", ctypes.c_ulong),
        ("dwYCountChars", ctypes.c_ulong),
        ("dwFillAttribute", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("wShowWindow", ctypes.c_ushort),
        ("cbReserved2", ctypes.c_ushort),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", ctypes.c_void_p),
        ("hStdOutput", ctypes.c_void_p),
        ("hStdError", ctypes.c_void_p),
    ]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", ctypes.c_void_p),
        ("hThread", ctypes.c_void_p),
        ("dwProcessId", ctypes.c_ulong),
        ("dwThreadId", ctypes.c_ulong),
    ]


def _create_with_shell_token(path: str, command: str, cwd: str | None) -> str:
    """'' when started, else why not."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    user32.GetShellWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    advapi32.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.DuplicateTokenEx.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.CreateProcessWithTokenW.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.POINTER(_StartupInfo),
        ctypes.POINTER(_ProcessInformation),
    ]

    shell = user32.GetShellWindow()
    if not shell:
        return "桌面没有在运行的 Windows 外壳"
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(shell, ctypes.byref(pid))
    if not pid.value:
        return "读不到桌面外壳的进程"
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid.value)
    if not process:
        return f"打不开桌面外壳进程，错误 {ctypes.get_last_error()}"
    token = ctypes.c_void_p()
    primary = ctypes.c_void_p()
    try:
        if not advapi32.OpenProcessToken(process, TOKEN_DUPLICATE, ctypes.byref(token)):
            return f"读不到桌面外壳的身份，错误 {ctypes.get_last_error()}"
        access = (
            TOKEN_QUERY
            | TOKEN_DUPLICATE
            | TOKEN_ASSIGN_PRIMARY
            | TOKEN_ADJUST_DEFAULT
            | TOKEN_ADJUST_SESSIONID
        )
        if not advapi32.DuplicateTokenEx(
            token, access, None, SECURITY_IMPERSONATION, TOKEN_PRIMARY, ctypes.byref(primary)
        ):
            return f"复制桌面外壳的身份失败，错误 {ctypes.get_last_error()}"
        startup = _StartupInfo()
        startup.cb = ctypes.sizeof(_StartupInfo)
        info = _ProcessInformation()
        # A writable copy: CreateProcess may change the command line in place.
        buffer = ctypes.create_unicode_buffer(command)
        if not advapi32.CreateProcessWithTokenW(
            primary,
            0,
            path,
            ctypes.cast(buffer, ctypes.c_wchar_p),
            0,
            None,
            cwd,
            ctypes.byref(startup),
            ctypes.byref(info),
        ):
            return f"Windows 没有启动它，错误 {ctypes.get_last_error()}"
        for handle in (info.hThread, info.hProcess):
            if handle:
                kernel32.CloseHandle(handle)
        return ""
    finally:
        for handle in (primary.value, token.value, process):
            if handle:
                kernel32.CloseHandle(handle)


def _tool_is_admin() -> bool:
    return bool(ctypes.windll.shell32.IsUserAnAdmin())
