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

Not on a day the Starter updates itself (4K 桌面分身 2026-12-18: 「棕色塵埃2Starter
更新失敗，將開始重新安裝」 three times, each about 2 minutes after the start).
The Starter (CSelfUpdater, SelfUpdater.cpp) checks for its own update before
anything else: it reads HKCU\\Software\\Neowiz\\BrownDust2Starter "version" and
needs an update when that value is missing or differs from the newest
``version`` in its config launcher_g.json or from its own FileVersion.
Then, when the command line holds ``usn=0`` (ours always does) and it is not
an Administrator, it logs 「Launcher update requires administrator privileges.
Requesting elevation...」 and starts itself again with ShellExecuteEx
"runas", a UAC prompt.  Nobody answers it in the clone or during an unattended
定时启动; UAC gives up after about 2 minutes, the Starter logs 「Failed to
restart with administrator privileges or user denied UAC」, cannot replace its
exe (owned by Administrators, Users may only read) and offers to reinstall.
Before 2026-12-16 the tool opened it as Administrator and it updated itself
without asking.  So the tool makes the same check first and opens it at its
own level when an update is due (``update_pending``).
"""

from __future__ import annotations

import ctypes
import json
import ntpath
import os
import urllib.request

from ok import Logger

logger = Logger.get_logger(__name__)

# Set to 1 to open the Starter at the tool's own level, as before 2026-12-16.
ENV_STARTER_ELEVATED = "OK_BD2_STARTER_ELEVATED"

# Where the Starter keeps the version it last installed (HKCU) and where it
# reads the newest one (binary strings, Starter 1.13.2.1036).
STARTER_VERSION_KEY = r"Software\Neowiz\BrownDust2Starter"
STARTER_VERSION_VALUE = "version"
STARTER_CONFIG_URL = "https://pc.bd2.pmang.cloud/browndust2starter/starter/config/launcher_g.json"
STARTER_CONFIG_VERSION_KEYS = ("version", "launcherVersion")
STARTER_CONFIG_TIMEOUT = 5.0

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_ASSIGN_PRIMARY = 0x0001
TOKEN_DUPLICATE = 0x0002
TOKEN_QUERY = 0x0008
TOKEN_ADJUST_DEFAULT = 0x0080
TOKEN_ADJUST_SESSIONID = 0x0100
SECURITY_IMPERSONATION = 2
TOKEN_PRIMARY = 1
TOKEN_USER = 1  # TOKEN_INFORMATION_CLASS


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
        update = update_pending(path)
    except Exception as exc:
        update = ""
        logger.warning(f"读不到官方启动器有没有更新（{type(exc).__name__}: {exc}），照常用普通身份打开")
    if update:
        logger.info(
            f"官方启动器今天要更新自己（{update}），普通身份更新不了、会要管理员确认，"
            "所以用工具自己的身份打开，让它直接更新"
        )
        return False
    try:
        why = _create_with_shell_token(path, command_line(path, arguments), cwd)
    except Exception as exc:  # a missing call on an old Windows, a ctypes error
        why = f"{type(exc).__name__}: {exc}"
    if why:
        logger.warning(f"官方启动器没能用普通身份打开（{why}），改用工具自己的身份打开")
        return False
    logger.info(f"官方启动器用普通身份打开（和桌面图示一样）：{command_line(path, arguments)}")
    return True


def _same_version(a: str, b: str) -> bool:
    return [part.strip() for part in a.split(".")] == [part.strip() for part in b.split(".")]


def update_pending(path: str, file_version=None, registry_version=None, server_version=None) -> str:
    """Why the Starter will want to update itself on this start, or ''.

    The same check as the Starter's own (see the module notes): the version in
    HKCU is missing, or differs from the newest one or from the exe's own.
    A version the tool cannot read is left out, the way the Starter would
    see it; the network is asked only when the local versions agree.
    """
    file_version = file_version or _file_version
    registry_version = registry_version or _registry_version
    server_version = server_version or _server_version
    registered = registry_version()
    if registered is None:
        return ""  # could not read the registry at all: no way to tell
    if not registered:
        return "登录表里没有记下启动器版本"
    own = file_version(path)
    if own and not _same_version(registered, own):
        return f"登录表记的是 {registered}，启动器本身是 {own}"
    newest = server_version()
    if newest and not _same_version(registered, newest):
        return f"本机是 {registered}，官方最新是 {newest}"
    return ""


def _registry_version(shell_sid=None) -> str | None:
    """The version the Starter will read: in the hive of the desktop user it
    is started as (HKEY_USERS\\<explorer's SID>), which is not the tool's own
    HKCU when the tool was elevated with another administrator's password
    (Codex review on #857).  The tool's HKCU when that SID cannot be read.
    '' when the key or value is missing, None when the registry cannot be
    read here."""
    try:
        import winreg
    except ImportError:
        return None
    try:
        sid = (shell_sid or _shell_user_sid)()
    except Exception:
        sid = ""
    if sid:
        root, subkey = winreg.HKEY_USERS, f"{sid}\\{STARTER_VERSION_KEY}"
    else:
        root, subkey = winreg.HKEY_CURRENT_USER, STARTER_VERSION_KEY
    try:
        with winreg.OpenKey(root, subkey) as key:
            value, _kind = winreg.QueryValueEx(key, STARTER_VERSION_VALUE)
    except FileNotFoundError:
        return ""
    except OSError:
        return None
    return str(value or "").strip()


def _shell_user_sid() -> str:
    """The SID (S-1-5-21-…) of the user the desktop shell runs as, or ''."""
    if os.name != "nt":
        return ""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    user32.GetShellWindow.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    advapi32.OpenProcessToken.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.GetTokenInformation.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
    ]
    advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p)]

    shell = user32.GetShellWindow()
    if not shell:
        return ""
    pid = ctypes.c_ulong(0)
    user32.GetWindowThreadProcessId(shell, ctypes.byref(pid))
    if not pid.value:
        return ""
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid.value)
    if not process:
        return ""
    token = ctypes.c_void_p()
    try:
        if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
            return ""
        needed = ctypes.c_ulong(0)
        advapi32.GetTokenInformation(token, TOKEN_USER, None, 0, ctypes.byref(needed))
        if not needed.value:
            return ""
        buffer = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, TOKEN_USER, buffer, needed, ctypes.byref(needed)):
            return ""
        # TOKEN_USER starts with SID_AND_ATTRIBUTES, whose first field is the SID pointer.
        sid_pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_void_p))[0]
        text = ctypes.c_wchar_p()
        if not advapi32.ConvertSidToStringSidW(sid_pointer, ctypes.byref(text)):
            return ""
        try:
            return text.value or ""
        finally:
            kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
    finally:
        if token.value:
            kernel32.CloseHandle(token.value)
        kernel32.CloseHandle(process)


def _file_version(path: str) -> str:
    """The exe's file version, all four parts like the Starter's own
    FileVersion (1.13.2.1036), or ''."""
    from src.compat.launcher_env import file_version

    return file_version(path, parts=4) or ""


def _server_version(opener=urllib.request.urlopen) -> str:
    """The newest Starter version from the Starter's own config, or '' when it
    cannot be read (then the Starter cannot download an update either)."""
    try:
        with opener(STARTER_CONFIG_URL, timeout=STARTER_CONFIG_TIMEOUT) as response:
            config = json.loads(response.read().decode("utf-8-sig", "replace"))
    except Exception as exc:
        logger.info(f"读不到官方启动器的最新版本（{type(exc).__name__}: {exc}）")
        return ""
    return _find_version(config)


def _find_version(config) -> str:
    """The top-level ``version`` (launcher_g.json on 4K 2026-12-18:
    "version": "1.13.2.1062", "env": "LIVE", "update_url": ...,
    "packages": [...]).  The packages' own versions inside are not it."""
    if not isinstance(config, dict):
        return ""
    for name in STARTER_CONFIG_VERSION_KEYS:
        for key, value in config.items():
            if str(key).casefold() == name.casefold() and isinstance(value, str) and value.strip():
                return value.strip()
    return ""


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
