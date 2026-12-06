"""Back up the game's and the tool's settings before a live test, put them back after.

Leo 2026-12-05 「測試絕不改你的電腦設定」: a live test for #719 set the game's
"Screenmanager Fullscreen mode" in the registry from 1 to 3 to open the game
windowed and never put it back; the 桌面分身 game then drew one flat colour.

Every live test on Leo's PCs (Remote Control helpers, Antigravity, by hand)
goes through this tool:

    python tools/live_test_guard.py run --name 719 -- <command> [args]
        backup, run the command, then put the settings back even when the
        command fails or is stopped (Ctrl+C).  Add --close-game to close the
        game first (it writes its settings back when it closes).
    python tools/live_test_guard.py backup --name 719
    ... test by hand or with your own script ...
    python tools/live_test_guard.py restore            (the newest backup)
    python tools/live_test_guard.py check              (what differs now)

What is backed up (.local-dev/settings-backup/<time>-<name>/):
- registry HKCU\\Software\\Gamfs\\BrownDust II: the game's own settings
  (screen mode, resolution, 画面模式, sound, language …), every value;
- the tool's settings: configs/ of this checkout and of the installed tool
  (%LOCALAPPDATA%\\yes-bd2\\data\\apps\\yes-bd2\\working\\configs).

Restore rules:
- The game must be closed: Unity writes its settings to the registry when it
  closes, so a value put back while it runs is overwritten.  With the game
  open, restore stops and says so (exit code 3); close the game, run restore.
  --close-game reaches only a game on this desktop: one in the 桌面分身
  (another Windows login) is closed with the tool's own clone flow.
- Registry: settings values (screen, resolution, 画面模式, quality, sound,
  language …) that differ are put back, and settings values that were not
  there at the backup are deleted.  Other values the game changed or added
  (account, progress, dates …) are listed, not touched: putting an old login
  back could sign Leo out.  --all puts those back (and deletes the new ones)
  too.
- Config files that changed or were deleted are put back; files the test
  added are deleted.  ``check`` counts added settings and files as changes.

``keep_until_exit()`` is the same for a Python tool that changes settings
itself (tools/dev/render_shell.py writes configs/ui_config.json).
"""

from __future__ import annotations

import argparse
import atexit
import base64
import datetime as _dt
import filecmp
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUP_DIR = ROOT / ".local-dev" / "settings-backup"
GAME_KEY = r"Software\Gamfs\BrownDust II"
GAME_EXE_NAMES = ("browndust ii.exe",)
# Settings a player picks in the game (Unity PlayerPrefs names end in _h<hash>).
SETTING_NAME = re.compile(
    r"screenmanager|unityselectmonitor|fullscreen|resolution|quality|language|"
    r"volume|sound|bgm|sfx|voice|graphic|fps|framerate|vsync|bright|display|"
    r"option|setting",
    re.IGNORECASE,
)
EXIT_GAME_OPEN = 3


def print(*parts, **kwargs):  # noqa: A001
    """print that never fails on a console that cannot show Chinese (cp1252,
    cp950): a restore must not stop halfway because of its own message."""
    import builtins

    stream = kwargs.get("file") or sys.stdout
    encoding = getattr(stream, "encoding", None) or "utf-8"
    text = kwargs.get("sep", " ").join(str(part) for part in parts)
    text = text.encode(encoding, "replace").decode(encoding, "replace")
    builtins.print(text, **{k: v for k, v in kwargs.items() if k != "sep"})


# ------------------------------------------------------------- registry ---


def _winreg():
    try:
        import winreg
    except ImportError:
        return None
    return winreg


def read_registry(winreg=None, key_path: str = GAME_KEY) -> dict | None:
    """Every value under the key (and its subkeys): {"sub\\name": [type, data]}.
    None when there is no such key or no registry (not Windows)."""
    winreg = winreg or _winreg()
    if winreg is None:
        return None
    values: dict[str, list] = {}

    def walk(path: str, prefix: str) -> bool:
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            return False
        with key:
            index = 0
            while True:
                try:
                    name, data, kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                values[prefix + name] = [kind, _encode(data)]
                index += 1
            index = 0
            subkeys = []
            while True:
                try:
                    subkeys.append(winreg.EnumKey(key, index))
                except OSError:
                    break
                index += 1
        for sub in subkeys:
            walk(path + "\\" + sub, prefix + sub + "\\")
        return True

    if not walk(key_path, ""):
        return None
    return values


def _encode(data):
    if isinstance(data, bytes):
        return {"b64": base64.b64encode(data).decode("ascii")}
    return data


def _decode(data):
    if isinstance(data, dict) and "b64" in data:
        return base64.b64decode(data["b64"])
    return data


def is_setting(name: str) -> bool:
    return bool(SETTING_NAME.search(name.rsplit("\\", 1)[-1]))


def registry_diff(before: dict | None, now: dict | None) -> dict:
    """{"changed": [...], "removed": [...], "added": [...]} value names."""
    before = before or {}
    now = now or {}
    return {
        "changed": sorted(n for n in before if n in now and before[n] != now[n]),
        "removed": sorted(n for n in before if n not in now),
        "added": sorted(n for n in now if n not in before),
    }


def write_registry_values(values: dict, names, winreg=None, key_path: str = GAME_KEY) -> list[str]:
    """Put ``names`` back as in ``values``; the names written."""
    winreg = winreg or _winreg()
    written = []
    for name in names:
        kind, data = values[name]
        sub, _, value_name = name.rpartition("\\")
        path = key_path + ("\\" + sub if sub else "")
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, value_name, 0, kind, _decode(data))
        written.append(name)
    return written


def delete_registry_values(names, winreg=None, key_path: str = GAME_KEY) -> list[str]:
    """Remove values the backup did not have; the names removed."""
    winreg = winreg or _winreg()
    removed = []
    for name in names:
        sub, _, value_name = name.rpartition("\\")
        path = key_path + ("\\" + sub if sub else "")
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, value_name)
        except FileNotFoundError:
            continue  # already gone
        removed.append(name)
    return removed


# ---------------------------------------------------------------- files ---


def config_folders() -> dict[str, Path]:
    """The tool's settings folders: this checkout's and the installed tool's."""
    folders = {"checkout": ROOT / "configs"}
    local = os.environ.get("LOCALAPPDATA")
    if local:
        folders["installed"] = (
            Path(local) / "yes-bd2" / "data" / "apps" / "yes-bd2" / "working" / "configs"
        )
    return folders


def _files(folder: Path) -> dict[str, Path]:
    if not folder.is_dir():
        return {}
    return {
        path.relative_to(folder).as_posix(): path for path in folder.rglob("*") if path.is_file()
    }


def copy_folder(source: Path, target: Path) -> int:
    count = 0
    for relative, path in _files(source).items():
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        count += 1
    return count


def folder_diff(saved: Path, live: Path) -> dict:
    saved_files, live_files = _files(saved), _files(live)
    return {
        "changed": sorted(
            name
            for name in saved_files
            if name in live_files
            and not filecmp.cmp(saved_files[name], live_files[name], shallow=False)
        ),
        "removed": sorted(name for name in saved_files if name not in live_files),
        "added": sorted(name for name in live_files if name not in saved_files),
    }


def restore_folder(saved: Path, live: Path, *, remove_added: bool = False) -> list[str]:
    """Copy changed and removed files back; with ``remove_added`` also delete
    files that were not there at the backup.  The names put back."""
    diff = folder_diff(saved, live)
    put_back = diff["changed"] + diff["removed"]
    for name in put_back:
        destination = live / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(saved / name, destination)
    if remove_added:
        for name in diff["added"]:
            (live / name).unlink()
    return put_back


# ----------------------------------------------------------------- game ---


def game_running() -> bool:
    """BrownDust II runs on this PC (main desktop or 桌面分身)."""
    try:
        import psutil
    except ImportError:
        psutil = None
    if psutil is not None:
        for process in psutil.process_iter(["name"]):
            if (process.info.get("name") or "").lower() in GAME_EXE_NAMES:
                return True
        return False
    if os.name != "nt":
        return False
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq BrownDust II.exe", "/NH"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return "browndust" in out.lower()


def _session_of(pid: int) -> int | None:
    """Windows login session of a process (the 桌面分身 is another one)."""
    try:
        import ctypes

        session = ctypes.c_ulong(0)
        if ctypes.windll.kernel32.ProcessIdToSessionId(int(pid), ctypes.byref(session)):
            return session.value
    except (AttributeError, OSError, ValueError):
        pass
    return None


def game_sessions() -> dict[int, int | None]:
    """{pid: session} of every running game."""
    try:
        import psutil
    except ImportError:
        return {}
    return {
        p.pid: _session_of(p.pid)
        for p in psutil.process_iter(["name"])
        if (p.info.get("name") or "").lower() in GAME_EXE_NAMES
    }


CLOSED, NOT_CLOSED, IN_CLONE = "closed", "not_closed", "in_clone"
CLOSE_MESSAGES = {
    NOT_CLOSED: "遊戲沒有關掉（可能有遊戲自己的對話框）：看一下畫面，關掉後再跑 restore。",
    IN_CLONE: (
        "遊戲開在桌面分身裡（另一個 Windows 登入），這裡關不到它。"
        "用工具自己的流程關分身（或在分身裡關遊戲），之後再跑 restore；不要直接結束分身程式。"
    ),
}


def close_game(wait: float = 30.0) -> str:
    """Close the game the way Alt+F4 does (never by force).

    CLOSED once it is gone; IN_CLONE when it runs in the 桌面分身 (another
    login: its windows cannot be reached from here, 2026-12-06 live test);
    NOT_CLOSED when it stayed open (a dialog of its own, say).
    """
    if not game_running():
        return CLOSED
    sessions = game_sessions()
    own = _session_of(os.getpid())
    if (
        own is not None
        and sessions
        and all(session is not None and session != own for session in sessions.values())
    ):
        return IN_CLONE
    try:
        import win32con
        import win32gui
        import win32process
    except ImportError:
        return NOT_CLOSED
    pids = {pid for pid, session in sessions.items() if session in (own, None)}

    def visit(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            if win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
                win32gui.PostMessage(hwnd, win32con.WM_SYSCOMMAND, win32con.SC_CLOSE, 0)

    win32gui.EnumWindows(visit, None)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not game_running():
            return CLOSED
        time.sleep(1)
    # The one on this desktop closed, another still runs in the 桌面分身.
    if all(pid not in pids for pid in game_sessions()):
        return IN_CLONE
    return NOT_CLOSED


# --------------------------------------------------------------- backup ---


def backup(name: str = "", *, folders: dict[str, Path] | None = None, winreg=None) -> Path:
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = BACKUP_DIR / (stamp + (f"-{_safe(name)}" if name else ""))
    suffix = 1
    while target.exists():
        suffix += 1
        target = target.with_name(f"{target.name}-{suffix}")
    target.mkdir(parents=True)
    registry = read_registry(winreg)
    folders = config_folders() if folders is None else folders
    meta = {
        "name": name,
        "at": stamp,
        "registry_key": "HKCU\\" + GAME_KEY,
        "registry_found": registry is not None,
        "folders": {label: str(path) for label, path in folders.items() if path.is_dir()},
        "game_running": game_running(),
    }
    (target / "registry.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    for label, path in folders.items():
        if path.is_dir():
            copy_folder(path, target / "configs" / label)
    (target / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return target


def _safe(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name)[:40]


def latest_backup() -> Path | None:
    if not BACKUP_DIR.is_dir():
        return None
    found = sorted(path for path in BACKUP_DIR.iterdir() if (path / "meta.json").is_file())
    return found[-1] if found else None


def _load(target: Path) -> tuple[dict, dict | None]:
    meta = json.loads((target / "meta.json").read_text(encoding="utf-8"))
    registry = json.loads((target / "registry.json").read_text(encoding="utf-8"))
    return meta, registry


def check(target: Path, *, winreg=None) -> dict:
    """What differs now from the backup."""
    meta, registry = _load(target)
    now = read_registry(winreg) if meta.get("registry_found") else None
    report = {"registry": registry_diff(registry, now) if registry is not None else None}
    for label, path in meta.get("folders", {}).items():
        report[f"configs:{label}"] = folder_diff(target / "configs" / label, Path(path))
    return report


def restore(target: Path, *, everything: bool = False, winreg=None, game_open=None) -> dict:
    """Put the settings back.  {"game_open": True} and nothing done while the game runs."""
    meta, registry = _load(target)
    running = game_running() if game_open is None else game_open
    if running:
        return {"game_open": True}
    result: dict = {
        "game_open": False,
        "registry": [],
        "registry_deleted": [],
        "registry_left": [],
        "configs": {},
        "configs_deleted": {},
    }
    if registry is not None:
        diff = registry_diff(registry, read_registry(winreg))
        names = diff["changed"] + diff["removed"]
        wanted = [n for n in names if everything or is_setting(n)]
        result["registry"] = write_registry_values(registry, wanted, winreg)
        # A setting the game wrote for the first time during the test (Codex
        # 12-06: it used to stay): remove it.  New account / progress values
        # stay unless --all.
        extra = [n for n in diff["added"] if everything or is_setting(n)]
        result["registry_deleted"] = delete_registry_values(extra, winreg)
        result["registry_left"] = [
            n for n in names + diff["added"] if n not in wanted and n not in extra
        ]
    for label, path in meta.get("folders", {}).items():
        saved = target / "configs" / label
        added = folder_diff(saved, Path(path))["added"]
        result["configs"][label] = restore_folder(saved, Path(path), remove_added=True)
        result["configs_deleted"][label] = added
    return result


def _print_restore(result: dict, target: Path) -> int:
    if result.get("game_open"):
        print(
            "遊戲還開著，沒有還原：遊戲關閉時會把設定寫回登錄檔，現在改回去會被蓋掉。\n"
            f"關掉遊戲後再跑：python tools/live_test_guard.py restore --backup {target}\n"
            "現在和備份不同的地方："
        )
        _print_check(check(target))
        return EXIT_GAME_OPEN
    print(f"已還原（備份 {target.name}）：")
    print(f"  遊戲登錄檔改回 {len(result['registry'])} 項：{', '.join(result['registry']) or '無'}")
    if result.get("registry_deleted"):
        print(
            f"  測試時新增的遊戲設定已刪掉 {len(result['registry_deleted'])} 項："
            f"{', '.join(result['registry_deleted'])}"
        )
    if result.get("registry_left"):
        print(
            f"  另有 {len(result['registry_left'])} 項遊戲自己改的值沒動（帳號、進度等）："
            f"{', '.join(result['registry_left'][:10])}；要一起改回加 --all"
        )
    for label, files in result.get("configs", {}).items():
        print(f"  工具設定 {label} 改回：{', '.join(files) or '無'}")
        deleted = result.get("configs_deleted", {}).get(label)
        if deleted:
            print(f"    測試新增的檔案已刪掉：{', '.join(deleted)}")
    return 0


def _print_check(report: dict) -> bool:
    clean = True
    for part, diff in report.items():
        if diff is None:
            print(f"{part}: 沒有備份（這台沒有遊戲登錄檔）")
            continue
        lines = [f"{kind} {', '.join(names)}" for kind, names in diff.items() if names]
        if part == "registry" and diff:
            # A setting the game added counts too (Codex 12-06).
            settings = [n for kind in ("changed", "removed", "added") for n in diff[kind]]
            if any(is_setting(n) for n in settings):
                clean = False
        elif any(diff.get(kind) for kind in ("changed", "removed", "added")):
            clean = False
        print(f"{part}: {'; '.join(lines) if lines else '和備份相同'}")
    return clean


# ------------------------------------------------------------ in-process ---


MANIFEST = "keep.json"


def keep_until_exit(paths, *, name: str = "", after_exit: bool = False) -> callable:
    """For a Python tool that changes settings itself: copy ``paths`` (files or
    folders) now; the returned function puts them back and removes what did
    not exist before.  It also runs at a normal exit.

    ``after_exit``: a small helper process waits for this one to end, then
    puts them back, so a tool that leaves with os._exit while its own threads
    still use the files (render_shell: deleting configs/ under a running app
    crashed it, 0xC0000005, 2026-12-06 live test) just exits.
    """
    saved = BACKUP_DIR / (
        "keep-"
        + _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        + (f"-{_safe(name)}" if name else "")
    )
    saved.mkdir(parents=True, exist_ok=True)
    entries = []
    for index, raw in enumerate(paths):
        path = Path(raw).resolve()
        copy = saved / str(index)
        if path.is_dir():
            copy_folder(path, copy)
            kind = "dir"
        elif path.is_file():
            shutil.copy2(path, copy)
            kind = "file"
        else:
            kind = "missing"
        entries.append({"path": str(path), "copy": str(copy), "kind": kind})
    (saved / MANIFEST).write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")

    def put_back() -> None:
        put_back_kept(saved)

    atexit.register(put_back)
    if after_exit:
        _start_put_back_after(saved, os.getpid())
    return put_back


def put_back_kept(saved: Path) -> list[str]:
    """Put back what keep_until_exit copied to ``saved``; once (the copy is
    removed afterwards, so a second call does nothing)."""
    manifest = saved / MANIFEST
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    try:
        manifest.unlink()
    except OSError:
        return []  # the other one (helper or atexit) is already on it
    problems = []
    for entry in entries:
        path, copy, kind = Path(entry["path"]), Path(entry["copy"]), entry["kind"]
        try:
            if kind == "missing":
                if path.is_dir():
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            elif kind == "file":
                shutil.copy2(copy, path)
            else:
                restore_folder(copy, path, remove_added=True)
        except OSError as exc:
            problems.append(f"{path}：{exc}")
            print(f"live_test_guard: 沒能還原 {path}：{exc}", file=sys.stderr)
    shutil.rmtree(saved, ignore_errors=True)
    return problems


def _start_put_back_after(saved: Path, pid: int) -> None:
    command = [sys.executable, str(Path(__file__).resolve()), "put-back", str(saved), str(pid)]
    options = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        options["start_new_session"] = True
    try:
        subprocess.Popen(command, **options)
    except OSError as exc:
        # The normal-exit path (atexit) still puts them back.
        print(f"live_test_guard: 沒能開還原小程式：{exc}", file=sys.stderr)


def _wait_for_exit(pid: int, limit: float = 6 * 3600) -> None:
    try:
        import psutil
    except ImportError:
        psutil = None
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if psutil is not None:
            if not psutil.pid_exists(pid):
                return
        else:
            try:
                os.kill(pid, 0)
            except OSError:
                return
        time.sleep(0.2)


# ------------------------------------------------------------------ CLI ---


def _say_close(result: str) -> None:
    if result != CLOSED:
        print(CLOSE_MESSAGES[result])


def _pick(arg: str | None) -> Path:
    target = Path(arg) if arg else latest_backup()
    if target is None or not (target / "meta.json").is_file():
        raise SystemExit("找不到備份：先跑 python tools/live_test_guard.py backup")
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("backup")
    one.add_argument("--name", default="")
    for command in ("restore", "check"):
        sub = commands.add_parser(command)
        sub.add_argument("--backup", help="backup folder (default: the newest)")
        if command == "restore":
            sub.add_argument("--all", action="store_true", help="also non-setting values")
            sub.add_argument("--close-game", action="store_true")
    later = commands.add_parser("put-back", help=argparse.SUPPRESS)
    later.add_argument("saved")
    later.add_argument("pid", type=int)
    run = commands.add_parser("run")
    run.add_argument("--name", default="")
    run.add_argument("--close-game", action="store_true", help="close the game before restoring")
    run.add_argument("--all", action="store_true")
    run.add_argument("cmd", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)

    if args.command == "put-back":
        _wait_for_exit(args.pid)
        return 1 if put_back_kept(Path(args.saved)) else 0
    if args.command == "backup":
        target = backup(args.name)
        print(f"已備份到 {target}")
        return 0
    if args.command == "check":
        clean = _print_check(check(_pick(args.backup)))
        return 0 if clean else 1
    if args.command == "restore":
        target = _pick(args.backup)
        if args.close_game:
            _say_close(close_game())
        return _print_restore(restore(target, everything=args.all), target)

    command = args.cmd[1:] if args.cmd[:1] == ["--"] else args.cmd
    if not command:
        parser.error("run needs a command after --")
    target = backup(args.name)
    print(f"已備份到 {target}")
    code = 1
    previous = signal.getsignal(signal.SIGINT)
    try:
        code = subprocess.call(command)
    except KeyboardInterrupt:
        code = 130
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # restore is not cut off
        if args.close_game:
            _say_close(close_game())
        restored = _print_restore(restore(target, everything=args.all), target)
        signal.signal(signal.SIGINT, previous)
    return code or restored


if __name__ == "__main__":
    sys.exit(main())
