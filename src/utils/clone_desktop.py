"""桌面分身: the game and the tool on a second desktop of the same Windows user.

The clone desktop is a Windows child session with its own mouse and
keyboard, so a run there never takes the user's mouse (BetterGI's 桌面分身
works the same way).  ``tools/clone_desktop/setup.ps1`` does the one-time
setup with one UAC prompt, and ``CloneDesktop.exe`` (built by it) shows the
clone desktop in a window and, after sign-in, starts this tool inside it.
首页's 「在桌面分身跑」 button starts it (Leo, 2026-10-03).
"""

from __future__ import annotations

import ctypes
import functools
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from src.compat.own_python import PYTHON_FLAGS
from src.utils import real_registry

REPO = Path(__file__).resolve().parents[2]
SETUP_SCRIPT = REPO / "tools" / "clone_desktop" / "setup.ps1"
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "bd2-auto" / "clone-desktop"
VIEWER = DATA_DIR / "CloneDesktop.exe"
# Written by the viewer: "started", "running PID" or "failed WHY".
LAUNCH_RESULT = DATA_DIR / "launch-result.txt"
# The tool in the clone asks the viewer outside to end the clone (做完关闭分身,
# Leo 2026-11-08): the viewer does what its own X does, 「直接關掉」 ("end") or
# 「搬回桌面」 ("move": sign out, then open the game on the player's desktop).
END_REQUEST = DATA_DIR / "end-request.txt"
# The tool's language for the viewer's own words (CloneDesktop.cs
# languagePath): written in 繁中, shown in 简中 when the tool is in 简中.
VIEWER_LANGUAGE = DATA_DIR / "language.txt"
END_JUST_CLOSE = "end"
END_MOVE_TO_DESKTOP = "move"
# Written by setup.ps1 at the first setup, deleted by 还原.
SETUP_STATE = DATA_DIR / "setup-state.json"
# The 「仅允许 Windows Hello 登录」 value found before 「帮我关掉」 turned it
# off; setup.ps1 -Undo (还原) puts it back and deletes the file (YES-BD2 #161,
# Leo 2026-12-21).  Its own file: SETUP_STATE existing means 「设定过」
# (viewer_removed), and 帮我关掉 can come before the first setup.
HELLO_BEFORE = DATA_DIR / "hello-only-before.txt"
# One task handed from a start button outside to the tool started in the clone.
JOB_FILE = DATA_DIR / "pending-run.json"
# The run in the clone, as the tool outside shows it (Leo, 2026-10-03 13:17:
# everything is watched and operated on the real desktop).
STATUS_FILE = DATA_DIR / "clone-status.json"
# "pause", "resume" or "stop" from the tool outside, done once by the tool inside.
CONTROL_FILE = DATA_DIR / "clone-control.txt"
# Left by whoever closes the 桌面分身 just before it does: the tool in it lets
# go of the graphics card and takes the file away (YES-BD2 #210; the viewer
# does the same, CloneDesktop.cs closingPath).
CLOSING_FILE = DATA_DIR / "clone-closing.txt"
CLOSING_WAIT_SECONDS = 3.0
# The tool in the clone writes STATUS_FILE every second; older = no tool there.
CLOSING_STATUS_SECONDS = 5.0
MODES = ("normal", "clone")


def _read_hklm(path: str, name: str):
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except (ImportError, OSError):
        return None


def supported() -> bool:
    """Windows Home (EditionID Core...) has no child sessions."""
    edition = _read_hklm(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "EditionID")
    return bool(edition) and not str(edition).startswith("Core")


def child_sessions_enabled() -> bool:
    try:
        enabled = ctypes.c_int(0)
        ok = ctypes.windll.wtsapi32.WTSIsChildSessionsEnabled(ctypes.byref(enabled))
    except (AttributeError, OSError):
        return False
    return bool(ok) and bool(enabled.value)


def ready() -> bool:
    """The one-time setup is done: the viewer is built and child sessions are on."""
    return VIEWER.exists() and child_sessions_enabled()


REMOTE_DESKTOP_SERVICE_KEY = r"SYSTEM\CurrentControlSet\Services\TermService"


def remote_desktop_service() -> str:
    """Can Windows' 「远程桌面服务」 (TermService) open the clone?

    The clone desktop is a Remote Desktop session of this PC to itself, so it
    needs that service.  System optimisers and trimmed Windows builds turn it
    off or remove it, and then the viewer only gets Windows' generic
    「无法连接到远程计算机」 (code 516) (player report, B站 2026-10-14).
    "ok", "disabled" (start type 4: 「帮我打开」 can fix it), "missing" (the
    service is gone: cannot be fixed here), "replaced" (another DLL such as
    RDP Wrapper, which BetterGI also says breaks the clone) or "unknown".
    """
    try:
        import winreg  # noqa: F401
    except ImportError:
        return "unknown"
    start = _read_hklm(REMOTE_DESKTOP_SERVICE_KEY, "Start")
    if start is None and _read_hklm(REMOTE_DESKTOP_SERVICE_KEY, "ImagePath") is None:
        return "missing"
    if start == 4:
        return "disabled"
    dll = _read_hklm(REMOTE_DESKTOP_SERVICE_KEY + r"\Parameters", "ServiceDll")
    if isinstance(dll, str) and dll and not dll.lower().rstrip("\"").endswith("termsrv.dll"):
        return "replaced"
    return "ok"


def enable_remote_desktop_service(wait: float = 20.0) -> bool:
    """Set 「远程桌面服务」 back to Windows' default start type (手动) for the
    player; the viewer starts it.  This lets no other PC in: Remote Desktop
    stays off (fDenyTSConnections is not touched).  Not elevated: one Windows
    confirmation for sc.exe.  True once the service is no longer disabled.
    """
    arguments = ["config", "TermService", "start=", "demand"]
    if is_admin():
        try:
            subprocess.run(
                ["sc.exe", *arguments],
                capture_output=True,
                timeout=30,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return remote_desktop_service() != "disabled"
    try:
        shell_execute = ctypes.windll.shell32.ShellExecuteW
        shell_execute.restype = ctypes.c_void_p
        result = shell_execute(
            None, "runas", "sc.exe", subprocess.list2cmdline(arguments), None, 0
        )
    except (AttributeError, OSError):
        return False
    if (result or 0) <= 32:
        return False
    from src.utils.press_confirm import wait_for

    return bool(
        wait_for(lambda: remote_desktop_service() != "disabled", wait, sleep=time.sleep, poll=0.5)
    )


# Windows' disconnect codes that mean the clone could not be reached at all
# (no sign-in was tried, so the password is not the problem): 260 / 1288 name
# lookup, 264 timeout, 516 connect failed, 520 host not found, 772 / 1028 /
# 2308 connection dropped.  Same list as CloneDesktop.cs.
CONNECT_FAILURES = frozenset({260, 264, 516, 520, 772, 1028, 1288, 2308})


def launch_failure(result: str) -> tuple[str, int | None]:
    """Split the viewer's "failed ..." line: ("noconnect", 516) when it could
    not reach the clone, ("nolistener", 516) when Windows' own part for the
    clone is not running either (YES-BD2 #207), otherwise ("other", None)."""
    words = result.split()
    if len(words) >= 3 and words[1] == "noconnect" and words[2].isdigit():
        return "nolistener" if "nolistener" in words[3:] else "noconnect", int(words[2])
    return "other", None


def viewer_removed() -> bool:
    """Set up once, but CloneDesktop.exe is gone: most likely an antivirus took it.

    The tool builds that program on the player's PC, so antivirus programs
    such as 360 or 火绒 may see an unknown program and remove it (review
    2026-10-09).
    """
    return SETUP_STATE.exists() and not VIEWER.exists()


HELLO_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\PasswordLess\Device"


def hello_only() -> bool:
    """A Microsoft account limited to Windows Hello cannot sign in to the clone.

    The setting is machine-wide but only bites a Microsoft account: a local
    account has no such switch in Settings and must not be stopped by it
    (clone thread 2026-10-10).  Not sure what the account is -> still stop.
    """
    value = _read_hklm(HELLO_KEY, "DevicePasswordLessBuildVersion")
    return value == 2 and microsoft_account() is not False


def microsoft_account() -> bool | None:
    """The current Windows user signs in with a Microsoft account; None = can't tell.

    Windows keeps the provider of each signed-in account under
    IdentityStore\\Cache\\<SID>; without that entry, a Microsoft account
    signed in to Windows leaves its identity under HKCU IdentityCRL.
    """
    linked = _internet_identity()
    if linked is not None:
        return linked
    try:
        import winreg
    except ImportError:
        return None
    sid = _current_user_sid()
    if sid:
        provider = _read_hklm(
            rf"SOFTWARE\Microsoft\IdentityStore\Cache\{sid}\IdentityCache\{sid}",
            "ProviderName",
        )
        if isinstance(provider, str) and provider:
            return "microsoftaccount" in provider.replace(" ", "").lower()
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\IdentityCRL\UserExtendedProperties",
        ) as key:
            return winreg.QueryInfoKey(key)[0] > 0
    except FileNotFoundError:
        return False
    except OSError:
        return None


class _UserInfo24(ctypes.Structure):
    _fields_ = [
        ("internet_identity", ctypes.c_int),
        ("flags", ctypes.c_ulong),
        ("provider", ctypes.c_wchar_p),
        ("principal", ctypes.c_wchar_p),
        ("sid", ctypes.c_void_p),
    ]


def _internet_identity() -> bool | None:
    """Windows' own answer (NetUserGetInfo level 24): this Windows user is
    linked to a Microsoft account.  None = Windows did not answer.

    A local account that only signed in to the Store or Office still leaves
    an HKCU IdentityCRL entry, so that entry alone wrongly stopped a local
    account with no switch to turn off (B站 UP, 2026-10-12).
    """
    identity = _windows_identity()
    return None if identity is None else identity[0]


def _windows_identity() -> tuple[bool, str, str] | None:
    """(linked to a Microsoft account, its e-mail or "", Windows user name)
    from NetUserGetInfo level 24.  None = Windows did not answer."""
    try:
        netapi = ctypes.windll.netapi32
        size = ctypes.c_ulong(257)
        name = ctypes.create_unicode_buffer(size.value)
        if not ctypes.windll.advapi32.GetUserNameW(name, ctypes.byref(size)):
            return None
        buffer = ctypes.c_void_p()
        if netapi.NetUserGetInfo(None, name.value, 24, ctypes.byref(buffer)) != 0:
            return None
    except (AttributeError, OSError):
        return None
    try:
        info = ctypes.cast(buffer, ctypes.POINTER(_UserInfo24)).contents
        return bool(info.internet_identity), str(info.principal or ""), name.value
    finally:
        netapi.NetApiBufferFree(buffer)


def sign_in_account() -> str | None:
    """The account the clone signs in to, as Windows itself knows it:
    MicrosoftAccount\\<e-mail> for a Microsoft account, MACHINE\\user for a
    local one.  None = Windows did not say (the viewer guesses as before).

    The viewer guessed from HKCU IdentityCRL, which a local account that only
    signed in to the Store or Xbox has too: it offered the Microsoft account,
    and the PC's own password could never sign in (player 2026-10-14).
    """
    identity = _windows_identity()
    if identity is None:
        return None
    linked, principal, user = identity
    if linked:
        return f"MicrosoftAccount\\{principal}" if "@" in principal else None
    machine = os.environ.get("COMPUTERNAME", "")
    return f"{machine}\\{user}" if machine and user else None


# The viewer's saved sign-in (CloneDesktop.cs SavedTarget, generic credential).
SAVED_SIGN_IN_TARGET = "bd2-auto/clone-desktop"


def saved_sign_in() -> bool:
    """The viewer kept a sign-in that worked; it uses that account itself."""
    try:
        advapi = ctypes.windll.advapi32
        pointer = ctypes.c_void_p()
        if not advapi.CredReadW(SAVED_SIGN_IN_TARGET, 1, 0, ctypes.byref(pointer)):
            return False
        advapi.CredFree(pointer)
        return True
    except (AttributeError, OSError):
        return False


@functools.lru_cache(maxsize=1)
def _current_user_sid() -> str | None:
    """``whoami /user``: S-1-5-21-... of the user running the tool."""
    try:
        result = subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    for part in result.stdout.replace('"', "").replace("\n", ",").split(","):
        if part.strip().startswith("S-1-"):
            return part.strip()
    return None


def viewer_running() -> bool:
    try:
        import psutil

        return any(
            (process.info.get("name") or "").lower() == "clonedesktop.exe"
            for process in psutil.process_iter(["name"])
        )
    except Exception:
        return False


def _session_of(pid: int) -> int | None:
    try:
        session = ctypes.c_ulong(0)
        if not ctypes.windll.kernel32.ProcessIdToSessionId(pid, ctypes.byref(session)):
            return None
    except (AttributeError, OSError):
        return None
    return session.value


def _console_session() -> int | None:
    try:
        return ctypes.windll.kernel32.WTSGetActiveConsoleSessionId()
    except (AttributeError, OSError):
        return None


def _viewer_in_other_session(own: int) -> bool:
    """CloneDesktop.exe runs in a session other than ``own`` (the clone's parent)."""
    try:
        import psutil

        processes = list(psutil.process_iter(["pid", "name"]))
    except Exception:
        return False
    for process in processes:
        if (process.info.get("name") or "").lower() != "clonedesktop.exe":
            continue
        session = _session_of(process.info["pid"])
        if session is None or session != own:
            return True
    return False


@functools.lru_cache(maxsize=1)
def in_clone() -> bool:
    """True when this process itself runs on the clone desktop.

    Not the console session is not enough: a player who opens the tool over
    ordinary Remote Desktop is not on the console either, and there the tool
    must still ask for Administrator, stay on screen, stop on a key press and
    leave the startup programs (Steam, Discord...) alone.  The clone exists
    only while its window (CloneDesktop.exe) is open in another session.  A
    process never changes session, so the answer is kept.
    """
    own = _session_of(os.getpid())
    console = _console_session()
    if own is not None and console is not None and own == console:
        return False
    if launched_in_clone():
        # The viewer said so (YES-BD2 #110): the search below missed the
        # clone on a player's PC, and the tool there asked for Administrator.
        return True
    if own is None or console is None:
        return False
    return _viewer_in_other_session(own)


# The viewer starts the tool in the clone with this flag, so the tool knows
# where it is without searching (YES-BD2 #110, 2026-12-05: on a player's PC
# the search missed it, the tool asked for Administrator inside the clone and
# nothing ran).  main.py takes it off sys.argv and keeps it in CLONE_ENV, so a
# restart of the tool in the clone (language change) still knows.
CLONE_FLAG = "--in-clone"
CLONE_ENV = "OK_BD2_IN_CLONE"


def launched_in_clone(environ=None) -> bool:
    environ = os.environ if environ is None else environ
    return environ.get(CLONE_ENV) == "1"


def take_clone_flag(argv: list[str], environ=None) -> bool:
    """main.py, first thing: True when the viewer started this tool in the clone."""
    environ = os.environ if environ is None else environ
    if CLONE_FLAG in argv:
        argv[:] = [arg for arg in argv if arg != CLONE_FLAG]
        environ[CLONE_ENV] = "1"
    return launched_in_clone(environ)


def child_session_id() -> int | None:
    try:
        session = ctypes.c_ulong(0)
        if not ctypes.windll.wtsapi32.WTSGetChildSessionId(ctypes.byref(session)):
            return None
    except (AttributeError, OSError):
        return None
    return session.value if session.value not in (0, 0xFFFFFFFF) else None


GAME_NAMES = {"browndust ii.exe"}
# Signing the clone out is the clone closing, not stuck: live 4K 2026-10-28,
# `logoff` at 20:39:23.2 and 「Session logoff succeeded」 at 20:39:44.1 (20.9 s)
# with the game and the tool in it.  The 20 s wait gave up 0.9 s before the
# clone was gone, so the run here never started.  Waited like a loading screen.
LOGOFF_WAIT_SECONDS = 45.0


def _tool_names() -> set[str]:
    return {os.path.basename(sys.executable).lower(), "python.exe", "pythonw.exe"}


def _in_clone_session(names: set[str]) -> bool:
    """A process named one of ``names`` runs on the 桌面分身 (seen from outside)."""
    child = child_session_id()
    if child is None or in_clone():
        return False
    try:
        import psutil
    except ImportError:
        return False
    for process in psutil.process_iter(["pid", "name"]):
        if (process.info.get("name") or "").lower() not in names:
            continue
        session = ctypes.c_ulong(0)
        if ctypes.windll.kernel32.ProcessIdToSessionId(process.info["pid"], ctypes.byref(session)):
            if session.value == child:
                return True
    return False


def tool_running_in_clone() -> bool:
    """The tool is open on the 桌面分身 (seen from the user's own desktop), busy or not."""
    return _in_clone_session(_tool_names())


def clone_open() -> bool:
    """The 桌面分身 still has the tool or the game in it (seen from outside)."""
    return _in_clone_session(_tool_names() | GAME_NAMES)


def _remove_tray_icons(pid) -> int:
    if not pid:
        return 0
    try:
        from src.compat.tray_ghost import remove_tray_icons

        return remove_tray_icons(pid)
    except Exception:
        return 0


def ask_capture_to_stop(wait: float = CLOSING_WAIT_SECONDS) -> bool:
    """From outside, before the clone is closed: the tool in it stops taking
    pictures first.  True when it did; never keeps the clone from closing."""
    try:
        if time.time() - STATUS_FILE.stat().st_mtime > CLOSING_STATUS_SECONDS:
            return False
        CLOSING_FILE.write_text("closing", encoding="utf-8")
    except OSError:
        return False
    for _ in range(max(1, round(wait / 0.1))):
        if not CLOSING_FILE.exists():
            return True
        time.sleep(0.1)
    try:
        CLOSING_FILE.unlink()
    except OSError:
        pass
    return False


def stop_own_capture() -> None:
    """In the clone: let go of the graphics card, this desktop is closing."""
    try:
        from ok import og

        from src.compat.windows_graphics import stop_for_session_end

        manager = getattr(og, "device_manager", None)
        stop_for_session_end(getattr(manager, "capture_method", None))
    except Exception as exc:
        from ok import Logger

        Logger.get_logger(__name__).warning(f"clone: capture not stopped before closing: {exc}")


def watch_closing(stop=None, look: float = 0.2) -> None:
    """In the clone, on its own thread: wait for CLOSING_FILE."""
    import threading

    stop = threading.Event() if stop is None else stop
    try:
        CLOSING_FILE.unlink()  # left from a clone before this one
    except OSError:
        pass
    while not stop.wait(look):
        if not CLOSING_FILE.exists():
            continue
        stop_own_capture()
        try:
            CLOSING_FILE.unlink()
        except OSError:
            pass


def end_clone(timeout: float = LOGOFF_WAIT_SECONDS) -> bool:
    """From outside: close the viewer and sign out the 桌面分身, as its X does.

    The game and the tool in it close with it.  The viewer goes first, or it
    would sign in to a new clone right after the sign-out.  True once nothing
    of the tool or the game is left in the clone.
    """
    child = child_session_id()
    if child is None or in_clone():
        return True
    try:
        import psutil
    except ImportError:
        return False
    ask_capture_to_stop()
    for process in psutil.process_iter(["name"]):
        if (process.info.get("name") or "").lower() != "clonedesktop.exe":
            continue
        # 强制结束前先拿掉它右下角的「桌面分身」图示，不留殘影（2K 2026-12-09）。
        _remove_tray_icons(getattr(process, "pid", None))
        try:
            process.terminate()
            process.wait(5)
        except psutil.NoSuchProcess:
            pass
        except Exception:
            return False
    try:
        subprocess.run(
            ["logoff", str(child)],
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not clone_open():
            return True
        time.sleep(0.5)
    return False


# The viewer looks every 2 s; a little over two looks plus the sign-out start.
END_REQUEST_WAIT_SECONDS = 10.0


def _viewer_processes() -> list:
    try:
        import psutil

        return [
            process
            for process in psutil.process_iter(["name"])
            if (process.info.get("name") or "").lower() == "clonedesktop.exe"
        ]
    except Exception:
        return []


def end_from_inside(how: str = END_JUST_CLOSE, wait: float = END_REQUEST_WAIT_SECONDS) -> bool:
    """From the tool in the clone: end the 桌面分身, the game and this tool with it.

    First way: leave END_REQUEST (``how``: END_JUST_CLOSE or END_MOVE_TO_DESKTOP)
    for the viewer outside, which does what its X does (this process ends
    there).  Only the viewer can open the game on the player's desktop.  Second way, when the viewer
    did not take it (an older viewer, or it is busy): close the viewer, else
    it would sign in to a new clone, and sign this session out.  False when
    neither worked; the clone is then left open and nothing else is touched.
    """
    if not in_clone():
        return False
    stop_own_capture()
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        END_REQUEST.write_text(how, encoding="utf-8")
        asked = True
    except OSError:
        asked = False
    deadline = time.monotonic() + wait  # 自己等：分身窗口在外面拿走要求，不是游戏画面
    while asked and time.monotonic() < deadline:
        if not END_REQUEST.exists():
            # Taken: the viewer is signing the clone out, this process with it.
            time.sleep(LOGOFF_WAIT_SECONDS)
            return True
        time.sleep(0.5)
    for process in _viewer_processes():
        try:
            process.terminate()
            process.wait(5)
        except Exception:
            pass
    if _viewer_processes():
        # Signing out with the viewer still open only opens a new, empty clone.
        try:
            END_REQUEST.unlink()
        except OSError:
            pass
        return False
    try:
        subprocess.run(
            ["logoff"],
            capture_output=True,
            timeout=LOGOFF_WAIT_SECONDS,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def run_setup(undo: bool = False) -> None:
    """Open a console window running setup.ps1; it asks for Administrator itself."""
    command = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SETUP_SCRIPT),
    ]
    if undo:
        command.append("-Undo")
    subprocess.Popen(command, cwd=str(REPO), creationflags=subprocess.CREATE_NEW_CONSOLE)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def _tool_command() -> tuple[str, str]:
    """How this tool was started, to start it the same way inside the clone,
    with :data:`CLONE_FLAG` so the tool there knows it is in the clone."""
    arguments = [arg for arg in sys.argv[1:] if arg != CLONE_FLAG] + [CLONE_FLAG]
    if getattr(sys, "frozen", False):
        return sys.executable, subprocess.list2cmdline(arguments)
    script = os.path.abspath(sys.argv[0])
    # Task Scheduler starts it in the clone with the player's own Python
    # settings; the flags leave them out (see own_python.py).
    return sys.executable, subprocess.list2cmdline([*PYTHON_FLAGS, script, *arguments])


VIEWER_SOURCE = REPO / "tools" / "clone_desktop" / "CloneDesktop.cs"


def update_viewer() -> None:
    """Rebuild the viewer when the tool brings a newer one (no Administrator needed).

    Same compiler and options as setup.ps1; skipped while the viewer is open.
    """
    try:
        if not VIEWER.exists() or VIEWER.stat().st_mtime >= VIEWER_SOURCE.stat().st_mtime:
            return
    except OSError:
        return
    if viewer_running():
        return
    windir = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    csc = windir / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    if not csc.exists():
        csc = windir / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe"
    built = VIEWER.with_suffix(".new.exe")
    command = [
        str(csc),
        "/nologo",
        "/codepage:65001",
        "/target:winexe",
        f"/out:{built}",
        "/r:System.Windows.Forms.dll",
        "/r:System.Drawing.dll",
        "/r:Microsoft.CSharp.dll",
        "/r:System.Core.dll",
        "/r:System.Management.dll",
        str(VIEWER_SOURCE),
    ]
    try:
        subprocess.run(
            command,
            capture_output=True,
            timeout=120,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        os.replace(built, VIEWER)
    except (OSError, subprocess.SubprocessError):
        # Keep the old viewer; it still works.
        try:
            built.unlink()
        except OSError:
            pass


def write_viewer_language() -> None:
    """Tell the viewer the tool's language (zh_CN, zh_TW, ...): a 简中 player
    could not read its 繁中 sign-in errors (player 2026-12-03).  A file, not
    an argument, so an older viewer that was not rebuilt still starts."""
    try:
        from src.ui.quest_theme import _app_locale_name

        name = _app_locale_name()
    except Exception:
        name = ""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if name:
            VIEWER_LANGUAGE.write_text(name, encoding="utf-8")
        else:
            VIEWER_LANGUAGE.unlink(missing_ok=True)
    except OSError:
        pass


def open_viewer(launch_tool: bool = True) -> bool:
    """Open the clone desktop; after sign-in the viewer starts this tool in it.

    The tool needs Administrator to start the game, and "Run as
    administrator" does not work inside the clone, so a tool that is not
    elevated opens the viewer through one Windows confirmation and the viewer
    starts the tool elevated.  False when the user said no to it.
    """
    leftovers = [LAUNCH_RESULT, END_REQUEST]
    if not viewer_running():
        # No clone, so no tool reads it: a pause/stop pressed for a run whose
        # clone then closed would otherwise stop the next clone's run.
        leftovers.append(CONTROL_FILE)
    for stale in leftovers:
        try:
            stale.unlink()
        except OSError:
            pass
    update_viewer()
    write_viewer_language()
    try:
        from src.utils import tray_mode

        # 设置「最小化到托盘」 (CloneDesktop.cs trayPath).
        tray_mode.sync_viewer()
    except Exception:
        pass
    try:
        from src.utils import clone_smooth

        # 设置「桌面分身画面更顺」 (CloneDesktop.cs smoothPath).
        clone_smooth.sync_viewer()
    except Exception:
        pass
    write_startup_list()
    try:
        open_paused[:] = pause_startup_programs()
    except Exception:
        # A helper: it never keeps the clone from opening.
        open_paused[:] = []
    not_paused = unpaused_in_real_registry()
    if not_paused:
        # The pause did not reach the registry Windows reads at sign-in, so
        # Steam would start in the clone and log the desktop's Steam off
        # (Leo 4K 2026-12-18 「你要開 但不能讓steam斷阿」): no clone then.
        restore_paused_startup()
        open_failure["why"] = "startup-pause"
        open_failure["names"] = not_paused
        return False
    args = []
    account = None if saved_sign_in() else sign_in_account()
    if account:
        args += ["-user", account]
    if launch_tool:
        exe, arguments = _tool_command()
        args += ["-launch", exe, "-args", arguments, "-cwd", os.getcwd()]
    try:
        from src.compat.starter_launch import starter_launch_uri

        # 搬回桌面 on close opens the game the way the official shortcut does.
        args += ["-move", starter_launch_uri()]
    except Exception:
        pass
    open_failure["why"] = ""
    if is_admin():
        try:
            subprocess.Popen([str(VIEWER), *args], cwd=str(DATA_DIR))
        except OSError:
            # Missing, or an antivirus refused to start it.
            open_failure["why"] = "blocked"
            restore_paused_startup()
            return False
        return True
    shell_execute = ctypes.windll.shell32.ShellExecuteW
    shell_execute.restype = ctypes.c_void_p
    result = shell_execute(
        None, "runas", str(VIEWER), subprocess.list2cmdline(args), str(DATA_DIR), 1
    )
    if (result or 0) > 32:
        return True
    # 5 (access denied) is the user's 「否」; anything else kept it from starting.
    open_failure["why"] = "declined" if result == 5 else "blocked"
    restore_paused_startup()
    return False


# Why the last open_viewer() returned False: "declined" or "blocked".
open_failure = {"why": ""}
# The startup programs the last open_viewer() paused, for the log.
open_paused: list[str] = []


def launch_result() -> str | None:
    """What the viewer reported about starting the tool, None while it has not."""
    try:
        return LAUNCH_RESULT.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def turn_off_hello_only(wait: float = 20.0) -> bool:
    """Turn off 「仅允许 Windows Hello 登录」 for the player: the same value
    the Settings switch writes.  Windows hides that switch when face,
    fingerprint and PIN are all unavailable, so two players could not find it
    (Leo 2026-10-12 chose a 「帮我关掉」 button).  Not elevated: one Windows
    confirmation for reg.exe.  True once the setting reads off.

    The value found first is kept in :data:`HELLO_BEFORE` so 还原 can put
    it back (YES-BD2 #161).
    """
    remember_hello_before()
    if is_admin():
        try:
            import winreg

            with winreg.CreateKeyEx(
                winreg.HKEY_LOCAL_MACHINE, HELLO_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.SetValueEx(
                    key, "DevicePasswordLessBuildVersion", 0, winreg.REG_DWORD, 0
                )
        except (ImportError, OSError):
            return False
        return not hello_only()
    arguments = subprocess.list2cmdline(
        [
            "add",
            "HKLM\\" + HELLO_KEY,
            "/v",
            "DevicePasswordLessBuildVersion",
            "/t",
            "REG_DWORD",
            "/d",
            "0",
            "/f",
        ]
    )
    try:
        shell_execute = ctypes.windll.shell32.ShellExecuteW
        shell_execute.restype = ctypes.c_void_p
        result = shell_execute(None, "runas", "reg.exe", arguments, None, 0)
    except (AttributeError, OSError):
        return False
    if (result or 0) <= 32:
        return False
    from src.utils.press_confirm import wait_for

    return bool(wait_for(lambda: not hello_only(), wait, sleep=time.sleep, poll=0.5))


def remember_hello_before() -> None:
    """Keep the Hello value from before the first 「帮我关掉」 for 还原.

    Only a value that is on (not 0, not missing) is kept, and only the first
    one: a second press after a declined Windows confirmation must not
    overwrite it.  Failing to write it never stops the turn-off itself.
    """
    if HELLO_BEFORE.exists():
        return
    value = _read_hklm(HELLO_KEY, "DevicePasswordLessBuildVersion")
    if not isinstance(value, int) or value == 0:
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        HELLO_BEFORE.write_text(str(value), encoding="utf-8")
    except OSError:
        pass


def request_job(
    task: str,
    run_mode: str | None = None,
    by_player: bool = True,
    scheduled: dict | None = None,
    stages: list[int] | None = None,
    items: list[str] | None = None,
) -> None:
    """``by_player`` False: 打开就自动跑 handed it over, not a press (a job
    file without the key is a press, as before).  ``scheduled``: 定时启动
    started it; the slot's own items and settings go with it, since the
    tool in the clone is another process.  ``stages``: the 塔洛斯 stages
    ticked on the page (left out: the stages not cleared).  ``items``: the
    only items 一键日常 does this once."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    job = {"task": task, "run_mode": run_mode, "at": time.time()}
    if stages is not None:
        job["stages"] = [int(stage) for stage in stages]
    if items is not None:
        job["items"] = [str(item) for item in items]
    if not by_player:
        job["by_player"] = False
    if scheduled is not None:
        job["scheduled"] = scheduled
    # The tool in the clone may be reading the job at that moment: the safe
    # writer tries the swap again a few times instead of failing the press.
    from src.compat.safe_json import write_text_atomic

    write_text_atomic(JOB_FILE, json.dumps(job, ensure_ascii=False))


def write_atomic(path: Path, payload: bytes) -> None:
    """Replace ``path`` in one step so the reader never sees half a file."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(payload)
    os.replace(temp, path)


def read_status(max_age: float, since: float | None = None) -> dict | None:
    """The clone's last published run state, None when missing or older than
    ``max_age``.  ``since`` (a ``time.time()``): only a state written after it,
    so a state the tool of an earlier clone left behind does not count as the
    new tool being up (Codex on #723, 2026-12-06)."""
    try:
        status = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(status, dict):
        return None
    try:
        at = float(status.get("at", 0))
    except (TypeError, ValueError):
        return None
    if time.time() - at > max_age or (since is not None and at < since):
        return None
    return status


def send_control(command: str) -> None:
    write_atomic(CONTROL_FILE, command.encode("utf-8"))


def take_control() -> str | None:
    try:
        command = CONTROL_FILE.read_text(encoding="utf-8").strip()
        CONTROL_FILE.unlink()
    except OSError:
        return None
    return command or None


def job_waiting(max_age: float) -> bool:
    """A start button outside handed a task the tool in the clone has not taken yet."""
    try:
        job = json.loads(JOB_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(job, dict) and time.time() - float(job.get("at", 0)) <= max_age


def clear_job() -> None:
    try:
        JOB_FILE.unlink()
    except OSError:
        pass


def take_job(max_age: float) -> dict | None:
    """The handed-over task, removed before it is returned; None when stale."""
    try:
        job = json.loads(JOB_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    clear_job()
    if not isinstance(job, dict) or time.time() - float(job.get("at", 0)) > max_age:
        return None
    return job


def reload_config(config) -> bool:
    """Re-read one ok-script ``Config`` from its file, in place, without saving.

    The tool outside and the tool in the clone share the configs folder but
    each keeps its own copy in memory, so a setting changed outside never
    reached a run in the clone (Leo, 2026-10-09: 镜中之战 kept clicking after
    he switched 舞台移动方式 to the keyboard).  Missing or broken files are
    left alone.
    """
    path = getattr(config, "config_file", None)
    if not path:
        return False
    try:
        current = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(current, dict):
        return False
    config.verify_config(current, config.default)
    return True


# Programs of the tool and the game, never closed in the clone.
KEEP_NAMES = {
    "python.exe",
    "pythonw.exe",
    "browndust ii.exe",
    "browndust2starter.exe",
    "explorer.exe",
    "conhost.exe",
    "cmd.exe",
}
_RUN_KEYS = (
    r"Software\Microsoft\Windows\CurrentVersion\Run",
    r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run",
)


def _exe_of_command(command: str) -> str | None:
    command = os.path.expandvars(command.strip())
    if command.startswith('"'):
        return command[1:].split('"', 1)[0]
    lowered = command.lower()
    end = lowered.find(".exe")
    return command[: end + 4] if end >= 0 else command.split(" ", 1)[0]


def startup_programs() -> set[str]:
    """Lower-case paths of the programs Windows starts at sign-in for this user."""
    paths: set[str] = set()
    try:
        winreg = real_registry.registry()
    except ImportError:
        return paths
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for key_path in _RUN_KEYS:
            try:
                with winreg.OpenKey(root, key_path) as key:
                    index = 0
                    while True:
                        try:
                            _name, value, _kind = winreg.EnumValue(key, index)
                        except OSError:
                            break
                        index += 1
                        exe = _exe_of_command(str(value))
                        if exe:
                            paths.add(os.path.normcase(exe))
            except OSError:
                continue
    folders = [
        Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup",
        Path(os.environ.get("PROGRAMDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup",
    ]
    for folder in folders:
        for link in folder.glob("*.lnk") if folder.is_dir() else ():
            try:
                import win32com.client

                target = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(link))
                if target.TargetPath:
                    paths.add(os.path.normcase(target.TargetPath))
            except Exception:
                continue
    return paths


def sign_in_task_programs() -> set[str]:
    """Programs of scheduled tasks that run at sign-in (logon or session-state triggers).

    Live 2026-10-03: 「Google Play Games Notifier」 (Bootstrapper.exe /bg, a
    session-state trigger) opened Google Play Games on the clone, which there
    only shows error SE102.  Read only: nothing is changed in Task Scheduler.
    """
    paths: set[str] = set()
    try:
        import win32com.client

        service = win32com.client.Dispatch("Schedule.Service")
        service.Connect()
    except Exception:
        return paths
    folders = [service.GetFolder("\\")]
    while folders:
        folder = folders.pop()
        try:
            folders.extend(folder.GetFolders(0))
            tasks = list(folder.GetTasks(0))
        except Exception:
            continue
        for task in tasks:
            try:
                if not task.Enabled:
                    continue
                definition = task.Definition
                # 9 = at logon, 11 = session state change (connect, unlock...).
                if not any(trigger.Type in (9, 11) for trigger in definition.Triggers):
                    continue
                for action in definition.Actions:
                    if action.Type == 0 and action.Path:
                        path = os.path.expandvars(str(action.Path).strip('"'))
                        paths.add(os.path.normcase(path))
            except Exception:
                continue
    return paths


STARTUP_LIST = DATA_DIR / "startup-programs.txt"
# Programs Windows starts through Task Scheduler at sign-in.
STARTUP_TASK_LIST = DATA_DIR / "startup-tasks.txt"
# Windows starts the startup programs from these at sign-in.
SIGN_IN_PARENTS = {"explorer.exe", "userinit.exe"}
# ... and the sign-in scheduled tasks from these.
TASK_PARENTS = {"svchost.exe", "taskhostw.exe"}


def _closable(path: str) -> bool:
    windows_dir = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    return not path.startswith(windows_dir) and os.path.basename(path) not in KEEP_NAMES


def write_startup_list() -> None:
    """For the viewer, which closes these on the clone the moment they start."""
    try:
        paths = sorted(path for path in startup_programs() if _closable(path))
        tasks = sorted(path for path in sign_in_task_programs() if _closable(path))
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        STARTUP_LIST.write_text("\n".join(paths), encoding="utf-8")
        STARTUP_TASK_LIST.write_text("\n".join(tasks), encoding="utf-8")
    except OSError:
        pass


@functools.lru_cache(maxsize=1)
def _sign_in_tasks_once() -> frozenset[str]:
    """Read once per run: walking Task Scheduler takes a moment."""
    return frozenset(sign_in_task_programs())


def close_startup_programs() -> list[str]:
    """In the clone, close the programs Windows started at sign-in (Leo, 2026-10-03).

    Only processes of this clone session whose program is one of this user's
    startup programs; the tool, the game and Windows' own programs stay.
    """
    if not in_clone():
        return []
    try:
        import psutil
    except ImportError:
        return []
    startup = startup_programs()
    tasks = _sign_in_tasks_once()
    windows_dir = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    own = ctypes.c_ulong(0)
    ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(own))
    closed = []
    for process in psutil.process_iter(["pid", "name", "exe"]):
        try:
            exe = process.info.get("exe")
            name = (process.info.get("name") or "").lower()
            if not exe or name in KEEP_NAMES:
                continue
            exe = os.path.normcase(exe)
            from_task = exe in tasks
            if exe.startswith(windows_dir) or not (exe in startup or from_task):
                continue
            session = ctypes.c_ulong(0)
            if not ctypes.windll.kernel32.ProcessIdToSessionId(
                process.info["pid"], ctypes.byref(session)
            ):
                continue
            if session.value != own.value:
                continue
            # Only what the sign-in started: a browser the game's launcher
            # opens (e.g. a Google login) is on the list too and must stay.
            parent = process.parent()
            parents = SIGN_IN_PARENTS | TASK_PARENTS if from_task else SIGN_IN_PARENTS
            if parent is None or (parent.name() or "").lower() not in parents:
                continue
            # Steam, Discord and others start helpers; close those too.
            for child in process.children(recursive=True):
                try:
                    child.terminate()
                except Exception:
                    pass
            process.terminate()
            closed.append(name)
        except Exception:
            continue
    return closed


# While the clone signs in, the startup programs are paused (Leo 2026-11-25).
# Closing them once they show up in the clone is too late for some: Steam
# allows one copy per PC, and the moment Windows started `steam.exe -silent`
# in the clone, the Steam on the real desktop quit ("user initiated logoff").
# 4K PC, 10-07 to 11-22: 28 of 28 clone sign-ins with Steam logged in on the
# desktop, LogOff in the same second as (or 1-2 s before) the sweep closed
# the clone's copy.  So the clone must never start them: Windows' own
# 「開機自啟 停用」 switch (Task Manager > Startup apps, the StartupApproved
# values) is set for each startup program the sweep would close, only for
# the sign-in, and put back as it was afterwards.  The desktop the player
# is on has signed in long ago, so it does not notice.
STARTUP_PAUSE_FILE = DATA_DIR / "startup-paused.json"
_APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
# Put back this long after the clone signed in: the sweep in the clone looks
# for late starters for 5 minutes too (SoundSwitch started 125 s after
# sign-in, live 2026-10-04).
RESTORE_AFTER_SIGN_IN_SECONDS = 300
# The viewer never opened (or closed): nothing to wait for.
RESTORE_NO_VIEWER_SECONDS = 30
# Sign-in can wait 10 minutes for a password; never longer than this in all.
PAUSE_MAX_SECONDS = 600 + RESTORE_AFTER_SIGN_IN_SECONDS + 60


def _shortcut_target(link: Path) -> str | None:
    try:
        import win32com.client

        target = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(link))
        return str(target.TargetPath) or None
    except Exception:
        return None


def _startup_entries() -> list[tuple[str, str, str, str]]:
    """(hive, StartupApproved subkey, value name, program) of each startup
    program Windows runs at sign-in, the way Task Manager's Startup apps
    lists them.  hive is "HKCU" or "HKLM"."""
    entries: list[tuple[str, str, str, str]] = []
    try:
        winreg = real_registry.registry()
    except ImportError:
        return entries
    runs = (
        ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run", "Run"),
        ("HKLM", r"Software\Microsoft\Windows\CurrentVersion\Run", "Run"),
        ("HKLM", r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "Run32"),
    )
    for hive, key_path, approved in runs:
        root = winreg.HKEY_CURRENT_USER if hive == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        try:
            with winreg.OpenKey(root, key_path) as key:
                index = 0
                while True:
                    try:
                        name, value, _kind = winreg.EnumValue(key, index)
                    except Exception:
                        break
                    index += 1
                    exe = _exe_of_command(str(value))
                    if name and exe:
                        entries.append((hive, approved, name, exe))
        except Exception:
            continue
    folders = (
        ("HKCU", Path(os.environ.get("APPDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup"),
        ("HKLM", Path(os.environ.get("PROGRAMDATA", "")) / r"Microsoft\Windows\Start Menu\Programs\Startup"),
    )
    for hive, folder in folders:
        for link in sorted(folder.glob("*.lnk")) if folder.is_dir() else ():
            target = _shortcut_target(link)
            if target:
                entries.append((hive, "StartupFolder", link.name, target))
    return entries


def _approved_root(winreg, hive: str):
    return winreg.HKEY_CURRENT_USER if hive == "HKCU" else winreg.HKEY_LOCAL_MACHINE


def _read_approved(winreg, hive: str, approved: str, name: str) -> bytes | None:
    """The StartupApproved value, None when there is none (= on)."""
    try:
        with winreg.OpenKey(_approved_root(winreg, hive), _APPROVED + "\\" + approved) as key:
            value, _kind = winreg.QueryValueEx(key, name)
    except OSError:
        return None
    return bytes(value) if isinstance(value, (bytes, bytearray)) else None


def _write_approved(winreg, hive: str, approved: str, name: str, value: bytes | None) -> bool:
    """Write (or with None remove) the value; False when Windows refused
    (all-users entries need Administrator)."""
    try:
        with winreg.CreateKeyEx(
            _approved_root(winreg, hive),
            _APPROVED + "\\" + approved,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE,
        ) as key:
            if value is None:
                try:
                    winreg.DeleteValue(key, name)
                except FileNotFoundError:
                    pass
            else:
                winreg.SetValueEx(key, name, 0, winreg.REG_BINARY, value)
    except OSError:
        return False
    return True


def startup_on(value: bytes | None) -> bool:
    """Windows starts it: no value, or an even first byte (02/06 = on,
    03/07 = turned off in Task Manager)."""
    return not value or value[0] % 2 == 0


def _paused_off_value() -> bytes:
    # 03 = off, then when it was turned off (FILETIME), as Task Manager writes it.
    filetime = int((time.time() + 11644473600) * 10_000_000)
    return bytes([3, 0, 0, 0]) + filetime.to_bytes(8, "little")


def _read_pause() -> dict | None:
    try:
        data = json.loads(STARTUP_PAUSE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("entries"), list) else None


def _save_pause(data: dict) -> None:
    if not data.get("entries"):
        try:
            STARTUP_PAUSE_FILE.unlink()
        except OSError:
            pass
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    write_atomic(STARTUP_PAUSE_FILE, json.dumps(data, ensure_ascii=False).encode("utf-8"))


def pause_startup_programs() -> list[str]:
    """Before the clone signs in: turn off, for this sign-in only, each startup
    program the sweep would close in the clone.  Names of the ones paused.

    What is to be put back is written down before each change, so a tool
    that closes halfway puts it back on its next start.  Ones the player
    already turned off are left alone.
    """
    restore_paused_startup()
    try:
        winreg = real_registry.registry()
    except ImportError:
        return []
    data = {"at": time.time(), "entries": []}
    paused = []
    for hive, approved, name, exe in _startup_entries():
        if not _closable(os.path.normcase(exe)):
            continue
        old = _read_approved(winreg, hive, approved, name)
        if not startup_on(old):
            continue
        new = _paused_off_value()
        entry = {
            "hive": hive,
            "key": approved,
            "name": name,
            "old": None if old is None else old.hex(),
            "new": new.hex(),
        }
        data["entries"].append(entry)
        _save_pause(data)
        if _write_approved(winreg, hive, approved, name, new):
            paused.append(name)
        else:
            data["entries"].remove(entry)
            _save_pause(data)
    return paused


def unpaused_in_real_registry() -> list[str]:
    """Names in startup-paused.json whose off value is not in the registry
    Windows reads (looked up through WMI, outside any private copy).  Empty
    when all landed, nothing is paused, or there is no WMI to look with."""
    data = _read_pause()
    if not data or not data["entries"]:
        return []
    state = real_registry.virtualized()
    if state is False:
        return []  # the registry this tool wrote is the real one
    view = real_registry.real_view()
    if view is None:
        # No WMI to look with.  A private copy that cannot be checked is
        # not trusted; otherwise (a player's PC without WMI) go on as before.
        return [e.get("name") for e in data["entries"]] if state else []
    missing = []
    for entry in data["entries"]:
        try:
            hive, approved, name = entry["hive"], entry["key"], entry["name"]
            new = bytes.fromhex(entry["new"])
        except (KeyError, TypeError, ValueError):
            continue
        try:
            with view.OpenKey(_approved_root(view, hive), _APPROVED + "\\" + approved) as key:
                value = bytes(view.QueryValueEx(key, name)[0])
        except FileNotFoundError:
            value = None
        except Exception:
            if state:
                missing.append(name)  # a private copy: unsure means not paused
            continue
        if value != new:
            missing.append(name)
    return missing


def restore_paused_startup() -> list[str]:
    """Put each paused startup program back as it was.  One the player changed
    in the meantime (e.g. in Task Manager) is theirs and stays as they set it.
    Names of the ones put back."""
    data = _read_pause()
    if data is None:
        _save_pause({})
        return []
    try:
        winreg = real_registry.registry()
    except ImportError:
        return []
    restored, left = [], []
    for entry in data["entries"]:
        try:
            hive, approved, name = entry["hive"], entry["key"], entry["name"]
            new = bytes.fromhex(entry["new"])
            old = None if entry.get("old") is None else bytes.fromhex(entry["old"])
        except (KeyError, TypeError, ValueError):
            continue
        if _read_approved(winreg, hive, approved, name) != new:
            continue
        if _write_approved(winreg, hive, approved, name, old):
            restored.append(name)
        else:
            left.append(entry)
    data["entries"] = left
    _save_pause(data)
    return restored


def startup_pause_done(now: float | None = None) -> bool:
    """The paused startup programs can go back: 5 minutes after the clone
    signed in (the viewer writes launch-result.txt then), when the viewer is
    not open, or after the longest sign-in wait."""
    data = _read_pause()
    if data is None:
        return STARTUP_PAUSE_FILE.exists()
    now = time.time() if now is None else now
    try:
        paused_at = float(data.get("at") or 0)
    except (TypeError, ValueError):
        paused_at = 0.0
    waited = now - paused_at
    if waited >= PAUSE_MAX_SECONDS or waited < 0:
        return True
    try:
        signed_in = LAUNCH_RESULT.stat().st_mtime
    except OSError:
        signed_in = None
    if signed_in is not None and signed_in >= paused_at - 1:
        if now - signed_in >= RESTORE_AFTER_SIGN_IN_SECONDS:
            return True
    return waited >= RESTORE_NO_VIEWER_SECONDS and not viewer_running()


def restore_paused_startup_when_done() -> list[str]:
    """Each few seconds, outside and in the clone: put the startup programs
    back once the clone's sign-in is over (and after a tool that closed)."""
    if not STARTUP_PAUSE_FILE.exists() or not startup_pause_done():
        return []
    return restore_paused_startup()


# Remote-control programs (player via Leo 2026-12-04: 「A电脑开着桌面分身，用B
# 电脑远控A电脑，远控画面是A电脑的桌面分身」).  The clone is a second signed-in
# session of the same user (2K probe 2026-12-04: console = session 1,
# clone = session 12, both Active, the clone an RDP-protocol session), and a
# remote-control program can only show a desktop it has a process on.  When
# its service also starts its desktop helper in the clone (a new sign-in of
# the same user), the remote view can follow the clone.  Its copy in the
# clone is closed for as long as the clone is open, so the one on the real
# desktop is the only one left; the real desktop's copy is never touched.
# Matched on the program's file name or on a folder in its path.
REMOTE_TOOL_NAMES = {
    "todesk.exe",
    "todesk_session.exe",
    "sunloginclient.exe",
    "sunloginremote.exe",
    "awesun.exe",
    "uuremote.exe",
    "gameviewer.exe",
    "rustdesk.exe",
    "anydesk.exe",
    "teamviewer.exe",
    "teamviewer_desktop.exe",
    "tv_w32.exe",
    "tv_x64.exe",
    "parsecd.exe",
    "sunshine.exe",
    "raylink.exe",
    "remoting_desktop.exe",
    "remoting_host.exe",
    "srserver.exe",
}
# UU远程 (NetEase; the player's, Leo 2026-12-04) is GameViewer inside:
# Netease\GameViewer\bin\GameViewer.exe, GameViewerServer.exe,
# GameViewerHealthd.exe, GameViewerLauncher.exe (service UUHostService).
# The player can install it anywhere, so the name alone counts too.
REMOTE_TOOL_PREFIXES = ("gameviewer", "todesk", "sunlogin", "awesun", "teamviewer")
REMOTE_TOOL_FOLDERS = (
    "todesk",
    "sunlogin",
    "awesun",
    "向日葵",
    "uuremote",
    "uu远程",
    "gameviewer",
    "rustdesk",
    "anydesk",
    "teamviewer",
    "parsec",
    "raylink",
    "chrome remote desktop",
    "splashtop",
)


def remote_tool(exe: str) -> bool:
    """The program is a remote-control program's (its name or its folder)."""
    return bool(remote_tool_maker(exe))


def remote_tool_maker(exe: str) -> str:
    """Which remote-control program ``exe`` belongs to ("" when none): the
    vendor folder or name prefix it matched, else its own file name.  All
    programs of one remote tool (UU远程's GameViewer, GameViewerServer,
    GameViewerHealthd...) share it."""
    path = os.path.normcase(exe or "").lower().replace("/", "\\")
    parts = [part for part in path.split("\\") if part]
    if not parts:
        return ""
    name = parts[-1]
    for prefix in REMOTE_TOOL_PREFIXES:
        if name.startswith(prefix):
            return prefix
    for word in REMOTE_TOOL_FOLDERS:
        if any(word in part for part in parts[:-1]):
            return word
    return name if name in REMOTE_TOOL_NAMES else ""


# YES-BD2 #116 (2026-12-08, UU远程 4.48, v0.5.31): UU's service starts its
# GameViewerServer.exe again in the clone each time it is closed there (the
# player saw it 「反复在分身会话中启动，随后被YES-BD2的远控程序清理逻辑结束」,
# also after restarting UU's service), and while the clone is open it never
# starts one on the real desktop: the PC shows 离线 to every other device.
# Closing such a program only takes the remote tool offline.  A remote tool
# whose programs come back in the clone REMOTE_RESPAWN_TIMES times within
# REMOTE_RESPAWN_SECONDS is its service's choice: it is left alone for as
# long as this tool runs in the clone (the remote view then shows the
# clone, but the PC stays online), and the player is told once.
REMOTE_RESPAWN_TIMES = 2
REMOTE_RESPAWN_SECONDS = 180.0
_remote_closed_at: dict[str, list[float]] = {}
remote_tools_left_open: set[str] = set()


def _remote_respawned(maker: str, now: float) -> bool:
    """``maker`` was closed REMOTE_RESPAWN_TIMES times lately and is back."""
    recent = [at for at in _remote_closed_at.get(maker, []) if now - at <= REMOTE_RESPAWN_SECONDS]
    _remote_closed_at[maker] = recent
    return len(recent) >= REMOTE_RESPAWN_TIMES


def close_remote_tools(left_now: list[str] | None = None) -> list[str]:
    """In the clone, close the remote-control programs running in this clone
    session; names of the ones closed.  Programs in any other session (the
    real desktop) and the tool, the game and Windows' own are never closed.
    A remote tool its service keeps starting again in the clone is left
    open from then on (see REMOTE_RESPAWN_TIMES); its name goes into
    ``left_now`` the first time."""
    if not in_clone():
        return []
    try:
        import psutil
    except ImportError:
        return []
    windows_dir = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    own = _session_of(os.getpid())
    if own is None:
        return []
    closed = []
    closed_makers: set[str] = set()
    for process in psutil.process_iter(["pid", "name", "exe"]):
        try:
            exe = process.info.get("exe")
            name = (process.info.get("name") or "").lower()
            if not exe or name in KEEP_NAMES:
                continue
            normal = os.path.normcase(exe)
            maker = "" if normal.startswith(windows_dir) else remote_tool_maker(normal)
            if not maker or maker in remote_tools_left_open:
                continue
            if _session_of(process.info["pid"]) != own:
                continue
            now = time.time()
            if maker in closed_makers:
                pass  # one more program of a tool closed on this same look
            elif _remote_respawned(maker, now):
                remote_tools_left_open.add(maker)
                if left_now is not None:
                    left_now.append(name or os.path.basename(normal))
                continue
            else:
                closed_makers.add(maker)
                _remote_closed_at.setdefault(maker, []).append(now)
            process.terminate()
            closed.append(name or os.path.basename(normal))
        except Exception:
            continue
    return closed


PLAY_GAMES_SERVICE = os.path.normcase(r"Google\Play Games\current\service\Service.exe")


# True when the last look left Play Games open because it still had the
# starter or the game under it (for the clone's log).
play_games_waiting = False


def _game_and_starter_names() -> set[str]:
    from src.game_path import get_game_exe_names, get_launcher_exe_names

    return {name.lower() for name in get_game_exe_names() + get_launcher_exe_names()}


def _starting_the_game(children, names: set[str]) -> bool:
    """Play Games still has the game's starter or the game under it."""
    for child in children:
        try:
            if (child.name() or "").lower() in names:
                return True
        except Exception:
            continue
    return False


def close_play_games_launcher() -> list[int]:
    """In the clone, close Google Play Games' own launcher once the game runs.

    Live 2026-10-04: starting BD2 through googleplaygames://launch in the
    clone starts Play Games' Service.exe there; Play Games does not support
    remote sessions, so it shows error SE102 over the game.  BD2 itself is
    started by the system-wide Play Games service and keeps running.  Only
    this clone session's copy is closed; the one on the real desktop stays.

    Live 2026-11-17 (4K, Leo): the Neowiz starter can hand the start to Play
    Games, whose Service.exe then runs Browndust2Starter.exe as its child,
    and the starter runs the game.  Closing Service.exe with everything
    under it then closed the game too (twice, each followed by a 3-minute
    wait).  While the starter or the game is still under Play Games it is
    left alone; it is closed on a later look, once the starter is done.
    The game and the starter are never closed here.
    """
    global play_games_waiting
    if not in_clone():
        return []
    try:
        import psutil
    except ImportError:
        return []
    keep = _game_and_starter_names()
    waiting = False
    own = ctypes.c_ulong(0)
    ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(own))
    closed = []
    for process in psutil.process_iter(["pid", "exe"]):
        try:
            exe = process.info.get("exe")
            if not exe or not os.path.normcase(exe).endswith(PLAY_GAMES_SERVICE):
                continue
            session = ctypes.c_ulong(0)
            if not ctypes.windll.kernel32.ProcessIdToSessionId(
                process.info["pid"], ctypes.byref(session)
            ):
                continue
            if session.value != own.value:
                continue
            children = process.children(recursive=True)
            if _starting_the_game(children, keep):
                waiting = True
                continue
            for child in children:
                try:
                    child.terminate()
                except Exception:
                    pass
            process.terminate()
            closed.append(process.info["pid"])
        except Exception:
            continue
    play_games_waiting = waiting
    return closed
