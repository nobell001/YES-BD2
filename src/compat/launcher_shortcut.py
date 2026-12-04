"""让「yes-bd2」捷径也先开启动器，玩家点哪个图示都会先更新。

PyAppify 启动器每次开工具后，会在开始菜单写一个「yes-bd2」捷径（用工具
的图示），桌面上有同名捷径也会改写；但这个捷径直接用 Python 开工具，
完全跳过启动器，所以不会自动更新，检查更新也问不到（YES-BD2 issue #2；
Leo 4K 10-09 实际点开确认）。启动器是别人的程序，没法改它写捷径的方式，
只能由工具在启动器写完之后（它在工具开起来 10 秒内写）把目标换成
启动器 exe，图示留着（Leo 10-09：只让启动器带这个图示，避免点错）。

只在安装版、不在桌面分身里做；源码版找不到启动器就什么都不做。

桌面上多出来的「yes-bd2 启动器」：启动器每次开工具，只要桌面有「yes-bd2」
捷径，就会在旁边再写一个「yes-bd2 启动器」（启动器语言换过，名字就变成
「啟動器」「Launcher」……，越积越多）。玩家删掉，下次开又出现（玩家回报
11-02「桌面有三个快捷」）。把「yes-bd2」改成开启动器之后，两个捷径开的是
同一个东西，所以只留「yes-bd2」，把指向同一个启动器的「启动器」捷径删掉。
桌面没有「yes-bd2」时不删（玩家自己只留启动器那个，启动器也不会再写）。

每次开工具桌面都闪出「yes-bd2 启动器」（Leo 12-04「每次启动桌面上会多一个
yesbd2启动器图标，退出去就没有了」）：启动器在工具开起来 1、2 秒内就写，
以前要等 20 秒才第一次去删，开着工具的前 20 多秒图示一直在桌面上；不到 20 秒
就关掉工具，那次根本不删。现在工具一开就先查一次，前 45 秒每 0.5 秒看一眼
桌面，那几个捷径一有变动就马上整理，图示最多闪半秒。
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path

from ok import Logger

logger = Logger.get_logger(__name__)

# The launcher writes its shortcuts as soon as it sees the tool running:
# check_running_on_start polls once a second for up to 10 s, so usually 1-2 s
# after the start.  Watch the shortcuts closely for WATCH_SECONDS (a slow PC
# included), then look a few more times.
WATCH_SECONDS = 45
WATCH_INTERVAL = 0.5
CHECK_AFTER_SECONDS = (60, 180)


def shortcut_paths(app_name: str, start_menu: Path, desktop: Path) -> list[Path]:
    return [start_menu / f"{app_name}.lnk", desktop / f"{app_name}.lnk"]


# PyAppify's message.app_launcher_name in every launcher language (locales/app.yml).
LAUNCHER_NAME_FORMS = (
    "{app} 启动器",
    "{app} 啟動器",
    "{app} Launcher",
    "Lanzador de {app}",
    "{app} ランチャー",
    "{app} 런처",
)


def is_launcher_shortcut_name(file_name: str, app_name: str) -> bool:
    """「yes-bd2 启动器.lnk」各语言的名字，含 Windows 复制出来的「 (2)」。"""
    stem, ext = os.path.splitext(file_name)
    if ext.casefold() != ".lnk":
        return False
    stem = re.sub(r" \(\d+\)$", "", stem).casefold()
    return any(stem == form.format(app=app_name).casefold() for form in LAUNCHER_NAME_FORMS)


def long_path(path: str) -> str:
    """The long form of a short (8.3) name such as RUNNER~1:
    a shortcut keeps the long form, so the two never read equal otherwise
    (YES-BD2 Build v0.2.28 2026-11-02: the launcher in the runner's 8.3
    temp folder, its shortcuts not removed).  Unchanged when not on Windows
    or when the path does not exist."""
    if os.name != "nt" or not path:
        return path
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetLongPathNameW(path, buffer, len(buffer))
    except Exception:
        return path
    return buffer.value if 0 < size < len(buffer) else path


def same_path(a: str, b: Path) -> bool:
    return bool(a) and os.path.normcase(os.path.abspath(long_path(a))) == os.path.normcase(
        os.path.abspath(long_path(str(b)))
    )


def _shell_link_target(link: Path) -> str:
    """The .lnk target through IShellLinkW, which takes any file name."""
    import pythoncom
    from win32com.shell import shell as win_shell

    shell_link = pythoncom.CoCreateInstance(
        win_shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, win_shell.IID_IShellLink
    )
    shell_link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(link))
    return str(shell_link.GetPath(win_shell.SLGP_RAWPATH)[0] or "")


def link_target(link: Path, shell) -> str:
    """WScript.Shell only opens names in the system code page: on a 繁中
    Windows 「yes-bd2 启动器.lnk」 reads as an empty shortcut (Leo 4K 11-02,
    the 简体 duplicate stayed on the desktop).  IShellLinkW first."""
    try:
        target = _shell_link_target(link)
        if target:
            return target
    except Exception:
        pass
    return str(shell.CreateShortcut(str(link)).TargetPath or "")


def extra_launcher_shortcuts(desktop: Path, launcher: Path, app_name: str, shell) -> list[Path]:
    """桌面上跟「yes-bd2」重复的启动器捷径；「yes-bd2」本身不开启动器时为空。"""
    main = desktop / f"{app_name}.lnk"
    if not main.is_file():
        return []
    if not same_path(link_target(main, shell), launcher):
        return []
    extra = []
    for link in sorted(desktop.iterdir()):
        if not link.is_file() or not is_launcher_shortcut_name(link.name, app_name):
            continue
        if same_path(link_target(link, shell), launcher):
            extra.append(link)
    return extra


def remove_extra_launcher_shortcuts(
    desktop: Path, launcher: Path, app_name: str, shell
) -> list[Path]:
    removed = []
    for link in extra_launcher_shortcuts(desktop, launcher, app_name, shell):
        try:
            link.unlink()
            removed.append(link)
        except OSError as exc:
            logger.warning(f"launcher shortcut: could not remove duplicate {link} ({exc})")
    if removed:
        logger.info(
            "launcher shortcut: removed desktop duplicates of "
            f"{app_name}.lnk (same launcher): {[p.name for p in removed]}"
        )
    return removed


def needs_retarget(target: str, launcher: Path) -> bool:
    if not target:
        return False
    return os.path.normcase(os.path.abspath(target)) != os.path.normcase(str(launcher))


def retarget(link: Path, launcher: Path, shell=None) -> bool:
    """Point ``link`` at the launcher; True when it was changed."""
    if not link.is_file():
        return False
    if shell is None:
        import win32com.client

        shell = win32com.client.Dispatch("WScript.Shell")
    shortcut = shell.CreateShortcut(str(link))
    if not needs_retarget(str(shortcut.TargetPath or ""), launcher):
        return False
    icon = str(shortcut.IconLocation or "")
    shortcut.TargetPath = str(launcher)
    shortcut.Arguments = ""
    shortcut.WorkingDirectory = str(launcher.parent)
    if icon and not icon.startswith(","):
        shortcut.IconLocation = icon  # keep the tool's picture
    shortcut.Save()
    return True


def shortcut_folders(shell) -> tuple[Path, Path]:
    """The Start Menu and Desktop folders the launcher writes to."""
    start_menu = (
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    )
    desktop = Path(str(shell.SpecialFolders("Desktop") or ""))
    return start_menu, desktop


def shortcuts_signature(folders, app_name: str) -> tuple:
    """Names and change times of 「yes-bd2」 and the launcher-name shortcuts:
    it changes whenever the launcher writes one of them.  Reads file names
    only (no shortcut is opened), so it is cheap to look often."""
    items = []
    main_name = f"{app_name}.lnk".casefold()
    for folder in folders:
        if str(folder) in ("", "."):
            continue  # no Desktop path: never read the working folder instead
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            if name.casefold() != main_name and not is_launcher_shortcut_name(name, app_name):
                continue
            try:
                items.append((str(folder), name, entry.stat().st_mtime_ns))
            except OSError:
                continue
    return tuple(sorted(items))


def watch_shortcuts(
    fix,
    signature,
    wait,
    watch_seconds: float = WATCH_SECONDS,
    interval: float = WATCH_INTERVAL,
    later=CHECK_AFTER_SECONDS,
) -> int:
    """Fix once now, then every time the shortcuts change during the first
    ``watch_seconds``, then once at each of ``later`` (seconds since the start).
    ``wait(seconds)`` returns True when the tool is closing.  Returns how many
    times ``fix`` ran."""

    def run_fix() -> None:
        try:
            fix()
        except Exception as exc:
            logger.warning(f"launcher shortcut: check failed ({exc})")

    runs = 1
    run_fix()
    seen = signature()
    elapsed = 0.0
    while elapsed < watch_seconds:
        if wait(interval):
            return runs
        elapsed += interval
        now = signature()
        if now != seen:
            runs += 1
            run_fix()
            seen = signature()  # the fix itself rewrote or removed some
    for at in later:
        if wait(max(0.0, at - elapsed)):
            return runs
        elapsed = max(elapsed, at)
        runs += 1
        run_fix()
    return runs


def fix_shortcuts(launcher: Path, app_name: str) -> list[Path]:
    import win32com.client

    shell = win32com.client.Dispatch("WScript.Shell")
    start_menu, desktop = shortcut_folders(shell)
    changed = []
    for link in shortcut_paths(app_name, start_menu, desktop):
        try:
            if retarget(link, launcher, shell):
                changed.append(link)
        except Exception as exc:
            logger.warning(f"launcher shortcut: could not update {link} ({exc})")
    if changed:
        logger.info(f"launcher shortcut: now opens the launcher: {[str(p) for p in changed]}")
    try:
        if desktop.is_dir() and str(desktop) not in ("", "."):
            remove_extra_launcher_shortcuts(desktop, launcher, app_name, shell)
    except Exception as exc:
        logger.warning(f"launcher shortcut: could not check desktop duplicates ({exc})")
    return changed


def install_launcher_shortcut_fix(script_dir: str | os.PathLike, exit_event=None) -> bool:
    """Start the background fix; False when there is nothing to do here."""
    import sys

    if sys.platform != "win32":
        return False
    from src.compat.launcher_env import find_install

    install = find_install(script_dir)
    if install is None:
        return False
    try:
        from src.utils.clone_desktop import in_clone

        if in_clone():
            return False
    except Exception:
        pass
    launcher, app_dir = install

    def run() -> None:
        try:
            import pythoncom

            pythoncom.CoInitialize()
        except Exception:
            pass
        try:
            import win32com.client

            folders = shortcut_folders(win32com.client.Dispatch("WScript.Shell"))
        except Exception as exc:
            logger.warning(f"launcher shortcut: could not find the shortcut folders ({exc})")
            folders = ()
        stop = exit_event if exit_event is not None else threading.Event()
        watch_shortcuts(
            fix=lambda: fix_shortcuts(launcher, app_dir.name),
            signature=lambda: shortcuts_signature(folders, app_dir.name),
            wait=stop.wait,
        )

    threading.Thread(target=run, name="LauncherShortcut", daemon=True).start()
    return True
