"""跑的时候游戏静音：玩家在「设置」里自己选，默认不静音（Leo 2026-10-09）。

开跑时在 Windows 的音量合成器里把游戏这个程序静音，不动游戏自己的音量设定；
跑完、停止或出错都恢复成开跑前的样子（本来就静音的就保持静音）。

Windows 会记住一个程序的静音：静音中被关掉的游戏（跑完自动关、闪退、关机、
桌面分身登出），下次打开还是静音。所以：
- 工具自己关游戏前先把声音还回去（``before_close``）；
- 来不及的，存一笔「欠一次取消静音」（``owed``）到 configs/game_sound.json，
  下一个打开的游戏（本机或桌面分身，同一个 Windows 帐号共用这份记忆）还回去；
  这笔记录只在真的还了以后才删（2026-12-08 玩家：关掉工具时被误删，之后每次
  开跑都以为是玩家自己静音的，游戏永远没声音）。
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
from pathlib import Path

from ok import Logger

from src.compat.safe_json import write_text_atomic

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = ROOT / "configs" / "game_sound.json"
MUTE_KEY = "mute_while_running"
# The game process this tool muted (and whether it was muted already), per
# Windows session: the tool in 桌面分身 shares this file with the one outside.
MUTED_KEY = "muted"
# Owed unmute for the next game: {"pid": game that closed muted, "since":
# time.time() it was found closed (0 = not known)}.  One per Windows account,
# not per session: the game's remembered mute is shared by 桌面分身 and desktop.
OWED_KEY = "owed"
# Leo 2026-12-08: a game left muted by a version before the fix (the owed
# unmute was lost) is taken as left over at the first run after the update;
# after that a game muted before the run stays muted.
LEFT_OVER_CHECKED_KEY = "left_over_checked"
# A game that just opened may have no sound yet; look again after this long.
RETRY_SECONDS = 3.0
# A game opened up to this long before the muted one was found closed still
# counts as "opened after it" (the tool looks once a second, clocks differ).
START_SLACK_SECONDS = 5.0


def _read() -> dict:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _write(saved: dict) -> None:
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SETTINGS_FILE, json.dumps(saved))
    except OSError as exc:
        logger.warning(f"game sound: not saved ({exc})")


def enabled() -> bool:
    """Read from the file each time: the tool in 桌面分身 shares the configs folder."""
    return bool(_read().get(MUTE_KEY, False))


def set_enabled(on: bool) -> None:
    saved = _read()
    saved[MUTE_KEY] = bool(on)
    _write(saved)


# ------------------------------------------------------------------ mixer


class _Mixer:
    """The game's entries in the Windows volume mixer (pycaw); tests use a fake."""

    @staticmethod
    def volumes(pid: int) -> list:
        from pycaw.utils import AudioUtilities

        return [
            session.SimpleAudioVolume
            for session in AudioUtilities.GetAllSessions()
            if session.ProcessId == pid
        ]


mixer = _Mixer()


def pid_of(hwnd: int) -> int:
    """The process of a window (0 when there is none or not on Windows)."""
    if not hwnd or sys.platform != "win32":
        return 0
    pid = ctypes.c_ulong(0)
    try:
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    except Exception:
        return 0
    return int(pid.value)


def _process_exists(pid: int) -> bool | None:
    """None when it cannot tell (no psutil, not Windows)."""
    if not pid:
        return False
    try:
        import psutil
    except ImportError:
        return None
    try:
        return bool(psutil.pid_exists(pid))
    except Exception:
        return None


def _process_started(pid: int) -> float | None:
    """When the process started (``time.time()``); None when not known."""
    try:
        import psutil

        return float(psutil.Process(pid).create_time())
    except Exception:
        return None


def _session_key() -> str:
    if sys.platform != "win32":
        return "0"
    session = ctypes.c_ulong(0)
    try:
        ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
    except Exception:
        return "0"
    return str(session.value)


def _volumes(pid: int) -> list:
    try:
        return list(mixer.volumes(pid))
    except Exception as exc:
        logger.warning(f"game sound: volume mixer not readable ({exc})")
        return []


def _set_mute(volumes: list, mute: bool) -> None:
    for volume in volumes:
        try:
            volume.SetMute(1 if mute else 0, None)
        except Exception as exc:
            logger.warning(f"game sound: mute not changed ({exc})")


# ------------------------------------------------------------------ runs

_lock = threading.RLock()
# What this tool muted: the game process and whether it was muted before.
_held = {"pid": 0, "was_muted": False}
_retry = {"pid": 0, "at": 0.0}
# Games the tool is closing: their sound was given back first; never muted again.
_closing: set[int] = set()
# Next time a game with no run going looks for an owed unmute in the file.
_owed_check = {"at": 0.0}


def holding() -> bool:
    return bool(_held["pid"])


def follow(running: bool, pid: int, now: float | None = None) -> None:
    """Called about once a second: mute the game while a run goes, give the
    sound back when it ends (also when the player turns the setting off)."""
    now = time.monotonic() if now is None else now
    with _lock:
        if pid and _closing and pid not in _closing:
            _closing.clear()  # a new game opened
        want = bool(running and pid and pid not in _closing and enabled())
        if _held["pid"] and (not want or _held["pid"] != pid):
            restore()
        if want and _held["pid"] != pid:
            _mute(pid, now)
        elif not want and pid and not _held["pid"]:
            _pay_owed(pid, now)


def _owed_for(pid: int, saved: dict) -> bool:
    """An owed unmute is for this game: the one that closed muted, or one
    opened after it closed (Windows gave it the remembered mute)."""
    owed = saved.get(OWED_KEY)
    if not isinstance(owed, dict):
        return False
    try:
        owed_pid = int(owed.get("pid") or 0)
        since = float(owed.get("since") or 0.0)
    except (TypeError, ValueError):
        return True
    if pid == owed_pid or since <= 0:
        return True
    started = _process_started(pid)
    return started is None or started >= since - START_SLACK_SECONDS


def _mute(pid: int, now: float) -> None:
    if _retry["pid"] == pid and now < _retry["at"]:
        return
    volumes = _volumes(pid)
    if not volumes:
        _retry.update(pid=pid, at=now + RETRY_SECONDS)
        return
    saved = _read()
    _adopt_stale_marks(saved)
    if _owed_for(pid, saved) or not saved.get(LEFT_OVER_CHECKED_KEY):
        # Muted only because this tool muted a game before it closed.
        was_muted = False
        saved.pop(OWED_KEY, None)
        saved[LEFT_OVER_CHECKED_KEY] = True
    else:
        try:
            was_muted = all(bool(volume.GetMute()) for volume in volumes)
        except Exception:
            was_muted = False
    _set_mute(volumes, True)
    _held.update(pid=pid, was_muted=was_muted)
    _retry.update(pid=0, at=0.0)
    marks = saved.get(MUTED_KEY) if isinstance(saved.get(MUTED_KEY), dict) else {}
    marks[_session_key()] = {"pid": pid, "was_muted": was_muted}
    saved[MUTED_KEY] = marks
    _write(saved)
    logger.info(f"game sound: muted the game while running (pid {pid}, was muted {was_muted})")


def restore() -> None:
    """Give the sound back now (run ended, setting off, tool closing).

    Nothing held: nothing to do; an owed unmute saved earlier stays saved.
    """
    with _lock:
        pid, was_muted = _held["pid"], _held["was_muted"]
        _held.update(pid=0, was_muted=False)
        _retry.update(pid=0, at=0.0)
        if not pid:
            return
        if was_muted:
            _forget_mark()
            return
        volumes = _volumes(pid)
        if not volumes:
            # The game closed while muted: its next start opens muted.
            _owe(pid, time.time())
            logger.info(f"game sound: game closed while muted (pid {pid}), sound back when it opens")
            return
        _forget_mark()
        _set_mute(volumes, False)
        logger.info(f"game sound: sound back (pid {pid})")


def before_close(pids) -> None:
    """The tool is about to close these game processes: give the sound back
    first, so Windows does not remember the game as muted, and do not mute
    them again while they close."""
    pids = {int(pid) for pid in pids or () if pid}
    if not pids:
        return
    with _lock:
        _closing.update(pids)
        if _held["pid"] in pids:
            restore()


def _owe(pid: int, since: float) -> None:
    saved = _read()
    marks = saved.get(MUTED_KEY)
    if isinstance(marks, dict):
        marks.pop(_session_key(), None)
    saved[OWED_KEY] = {"pid": int(pid or 0), "since": float(since)}
    _write(saved)


def _adopt_stale_marks(saved: dict) -> bool:
    """Marks of another Windows session (桌面分身) whose game is gone (the
    clone logged off mid-run): its tool will not give the sound back, the next
    game opens muted.  Turned into an owed unmute here; True when any was."""
    marks = saved.get(MUTED_KEY)
    if not isinstance(marks, dict):
        return False
    changed = False
    for key in list(marks):
        if key == _session_key():
            continue
        mark = marks[key]
        if not isinstance(mark, dict) or mark.get("was_muted"):
            continue
        try:
            pid = int(mark.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        if _process_exists(pid) is not False:
            continue  # still running there, or cannot tell
        marks.pop(key)
        saved[OWED_KEY] = {"pid": pid, "since": 0.0}
        changed = True
    return changed


def _pay_owed(pid: int, now: float) -> None:
    if now < _owed_check["at"]:
        return
    _owed_check["at"] = now + RETRY_SECONDS
    saved = _read()
    if _adopt_stale_marks(saved):
        _write(saved)
    if not _owed_for(pid, saved):
        return  # nothing owed, or owed to a game opened later
    volumes = _volumes(pid)
    if not volumes:
        return  # opened, no sound yet: look again later
    saved.pop(OWED_KEY, None)
    _write(saved)
    _set_mute(volumes, False)
    _owed_check["at"] = 0.0
    logger.info(f"game sound: sound back after the game reopened (pid {pid})")


def _forget_mark() -> dict | None:
    saved = _read()
    marks = saved.get(MUTED_KEY)
    if not isinstance(marks, dict) or _session_key() not in marks:
        return None
    mark = marks.pop(_session_key())
    saved[MUTED_KEY] = marks
    _write(saved)
    return mark if isinstance(mark, dict) else None


def restore_left_over() -> None:
    """At start: a tool that closed mid-run left the game muted; unmute it."""
    with _lock:
        marks = _read().get(MUTED_KEY)
        mark = marks.get(_session_key()) if isinstance(marks, dict) else None
        if not isinstance(mark, dict):
            return
        if mark.get("was_muted"):
            _forget_mark()
            return
        try:
            pid = int(mark.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        volumes = _volumes(pid) if pid else []
        if volumes:
            _forget_mark()
            _set_mute(volumes, False)
            logger.info(f"game sound: sound back after the tool closed mid-run (pid {pid})")
            return
        # That game is gone (or has no sound now): the next one opens muted;
        # give it back then.  When it closed is not known.
        _owe(pid, 0.0)
        logger.info(f"game sound: game left muted by a closed tool (pid {pid}), sound back when it opens")
