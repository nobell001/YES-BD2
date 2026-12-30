"""跑的时候游戏静音：玩家在「设置」里自己选，默认不静音（Leo 2026-10-09）。

开跑时在 Windows 的音量合成器里把游戏这个程序静音，不动游戏自己的音量设定；
跑完、停止或出错都恢复成开跑前的样子（本来就静音的就保持静音）。

Windows 会记住一个程序的静音：静音中被关掉的游戏（跑完自动关、闪退、关机、
桌面分身登出），下次打开还是静音；重装游戏也不会清掉。而且每个输出装置（喇叭、
耳机、萤幕、桌面分身的远端音讯）分开记：在耳机上静音的，换到喇叭有声音，换回
耳机还是静音（2026-12-22 用无声小程序在 2K 实测）。所以：
- 静音时记下是在哪几个输出装置静音的，每一个都要各自还；
- 工具自己关游戏前先把声音还回去（``before_close``）；
- 来不及的（游戏关了、耳机拔了、混音器报错），存一笔「欠一次取消静音」
  （``owed``，一个输出装置一笔）到 configs/game_sound.json，等游戏又在那个装置
  上出声时还回去；真的还了以后才删这笔记录（2026-12-08 玩家：关掉工具时被误
  删，之后每次开跑都以为是玩家自己静音的，游戏永远没声音）。以前只看当时的
  预设装置，跑的途中换过耳机就会漏掉原来那一个；
- 玩家把这个开关关掉：之后看到游戏在哪个输出装置上，就在那里取消静音一次，不管
  是谁静音的（2026-12-17 玩家：开关、重下、重开游戏都还是没声音——工具没有记录
  时，以前切开关什么都不做）。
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

from src.compat.safe_json import read_text_retrying, write_text_atomic

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[2]
SETTINGS_FILE = ROOT / "configs" / "game_sound.json"
MUTE_KEY = "mute_while_running"
# The loudspeaker on the pages was pressed: silent at once and for as long as it
# stays pressed, run or no run (Leo 2026-12-30 「我希望點擊就生效 就像windows右下
# 那樣」).  A setting saved before that, or made in 设置, only covers the runs.
ALWAYS_KEY = "mute_always"
# The game process this tool muted, the outputs it muted it on (and whether it
# was muted on all of them already), per Windows session: the tool in 桌面分身
# shares this file with the one outside.
MUTED_KEY = "muted"
# Owed unmutes: {output id: {"pid": game that closed muted, "since":
# time.time() it was found closed (0 = not known)}}.  ANY_OUTPUT: written by a
# version before 2026-12-22, which did not save the output.
OWED_KEY = "owed"
ANY_OUTPUT = ""
# Outputs whose left-over mute was looked for.  Leo 2026-12-08: a game left
# muted by a version that lost the owed unmute is taken as left over at the
# first run; after that a game muted before the run stays muted.
CHECKED_KEY = "left_over_outputs"
# Only there after the player turned the setting off: the outputs where the
# game got its sound back since then (once each).
GIVE_BACK_KEY = "give_back_done"
# A game that just opened may have no sound yet; look again after this long.
RETRY_SECONDS = 3.0
# Its sound was looked at: next look (another output in use) after this long.
LOOK_AGAIN_SECONDS = 30.0
# Outputs kept in each list of the file (the newest).
MAX_OUTPUTS = 30
# A game opened up to this long before the muted one was found closed still
# counts as "opened after it" (the tool looks once a second, clocks differ).
START_SLACK_SECONDS = 5.0


def _read() -> dict:
    try:
        # A file busy for a moment (the tool in 桌面分身, an antivirus scan) read
        # as empty would be written back empty: setting and owed unmute lost.
        saved = json.loads(read_text_retrying(SETTINGS_FILE))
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


def _wanted_now(running: bool) -> bool:
    saved = _read()
    return bool(saved.get(MUTE_KEY, False) and (running or saved.get(ALWAYS_KEY, False)))


def set_enabled(on: bool, always: bool = False) -> None:
    """``always``: also while nothing runs."""
    with _lock:
        saved = _read()
        saved[MUTE_KEY] = bool(on)
        saved[ALWAYS_KEY] = bool(on and always)
        if not on:
            # Turned off by the player: the game gets its sound back wherever
            # it is seen next, even with no record of why it is muted.
            saved[GIVE_BACK_KEY] = []
            saved[CHECKED_KEY] = []
            _owed_check["at"] = 0.0
        _write(saved)


# ------------------------------------------------------------------ mixer


class _Mixer:
    """The game's entries in the Windows volume mixer (pycaw); tests use a fake."""

    @staticmethod
    def volumes(pid: int) -> list:
        """``(output id, volume)`` on every output in use, not only the default
        one: Windows remembers a mute per output."""
        import comtypes
        from pycaw.api.audioclient import ISimpleAudioVolume
        from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
        from pycaw.constants import DEVICE_STATE, EDataFlow
        from pycaw.utils import AudioUtilities

        outputs = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(
            EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value
        )
        sounds = []
        for index in range(outputs.GetCount()):
            try:
                device = outputs.Item(index)
                output = _output_key(device.GetId())
                manager = device.Activate(
                    IAudioSessionManager2._iid_, comtypes.CLSCTX_ALL, None
                ).QueryInterface(IAudioSessionManager2)
                sessions = manager.GetSessionEnumerator()
                for number in range(sessions.GetCount()):
                    control = sessions.GetSession(number).QueryInterface(IAudioSessionControl2)
                    if control.GetProcessId() == pid:
                        sounds.append((output, control.QueryInterface(ISimpleAudioVolume)))
            except Exception as exc:  # unplugged just now: the others still count
                logger.warning(f"game sound: an output is not readable ({exc})")
        return sounds


def _output_key(device_id) -> str:
    """The GUID at the end of an output's id.  The number before it is the
    Windows session for 桌面分身's remote audio ({3.0.0.00000004}.{…}, then
    …05 the next time the clone opens; 2K 2026-12-22): the same output."""
    return str(device_id).rpartition("}.")[2]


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


def _volumes(pid: int) -> dict[str, list]:
    """The game's sounds by output id."""
    found: dict[str, list] = {}
    if not pid:
        return found  # process 0 is Windows' own system sounds
    try:
        for output, volume in mixer.volumes(pid):
            found.setdefault(output, []).append(volume)
    except Exception as exc:
        logger.warning(f"game sound: volume mixer not readable ({exc})")
    return found


def _is_muted(volumes: list) -> bool:
    try:
        return all(bool(volume.GetMute()) for volume in volumes)
    except Exception:
        return False


def _set_mute(volumes: list, mute: bool) -> bool:
    """False when any of them did not take it."""
    done = True
    for volume in volumes:
        try:
            volume.SetMute(1 if mute else 0, None)
            done = bool(volume.GetMute()) == mute and done
        except Exception as exc:
            logger.warning(f"game sound: mute not changed ({exc})")
            done = False
    return done


def _unmute(pid: int, outputs: list) -> list:
    """Give the sound back on these outputs; those where it could not be done
    (game closed, output unplugged, mixer error) are returned: still owed."""
    found = _volumes(pid)
    given = {output for output, volumes in found.items() if _wanted(output, outputs) and _set_mute(volumes, False)}
    return [output for output in outputs if output not in given and not (output == ANY_OUTPUT and given)]


def _wanted(output: str, outputs) -> bool:
    return output in outputs or ANY_OUTPUT in outputs


def _names(outputs) -> str:
    """The end of each output's id, to tell them apart in a player's log."""
    return ", ".join(output.rstrip("}")[-8:] or "any" for output in outputs) or "none"


# ------------------------------------------------------------------ runs

_lock = threading.RLock()
# What this tool muted: the game process and the outputs (none: it was muted
# on all of them already).
_held: dict = {"pid": 0, "outputs": []}
_retry = {"pid": 0, "at": 0.0}
# Games the tool is closing: their sound was given back first; never muted again.
_closing: set[int] = set()
# Next time the game ``pid`` with no run going is looked at for an owed unmute.
_owed_check = {"pid": 0, "at": 0.0}


def holding() -> bool:
    return bool(_held["pid"])


def follow(running: bool, pid: int, now: float | None = None) -> None:
    """Called about once a second and on every press: mute the game while a run
    goes (or all the time, ``ALWAYS_KEY``), give the sound back when it ends
    (also when the player turns the setting off)."""
    now = time.monotonic() if now is None else now
    with _lock:
        if pid and _closing and pid not in _closing:
            _closing.clear()  # a new game opened
        want = bool(pid and pid not in _closing and _wanted_now(running))
        if _held["pid"] and (not want or _held["pid"] != pid):
            restore()
        if want and _held["pid"] != pid:
            _mute(pid, now)
        elif not want and pid and not _held["pid"]:
            _pay_owed(pid, now)


def _owed(saved: dict) -> dict[str, dict]:
    """Owed unmutes by output (a file of an older version has just one)."""
    owed = saved.get(OWED_KEY)
    if not isinstance(owed, dict):
        return {}
    if "pid" in owed or "since" in owed:
        return {ANY_OUTPUT: owed}
    return {output: entry for output, entry in owed.items() if isinstance(entry, dict)}


def _save_owed(saved: dict, owed: dict[str, dict]) -> None:
    if owed:
        # An output that never comes back is not kept for good.
        saved[OWED_KEY] = dict(list(owed.items())[-MAX_OUTPUTS:])
    else:
        saved.pop(OWED_KEY, None)


def _due(pid: int, owed: dict[str, dict]) -> list:
    """The outputs with an owed unmute for this game: the one that closed
    muted, or one opened after it closed (Windows gave it the remembered mute)."""
    return [output for output, entry in owed.items() if _owed_for(pid, entry)]


def _owed_for(pid: int, entry: dict) -> bool:
    try:
        owed_pid = int(entry.get("pid") or 0)
        since = float(entry.get("since") or 0.0)
    except (TypeError, ValueError):
        return True
    if pid == owed_pid or since <= 0:
        return True
    started = _process_started(pid)
    return started is None or started >= since - START_SLACK_SECONDS


def _list(saved: dict, key: str) -> list:
    return list(saved[key]) if isinstance(saved.get(key), list) else []


def _mark_outputs(mark: dict) -> list:
    """The outputs a saved mark muted ([] when all were muted before)."""
    if mark.get("was_muted"):
        return []
    outputs = mark.get("outputs")
    return list(outputs) if isinstance(outputs, list) and outputs else [ANY_OUTPUT]


def _mute(pid: int, now: float) -> None:
    if _retry["pid"] == pid and now < _retry["at"]:
        return
    found = _volumes(pid)
    if not found:
        _retry.update(pid=pid, at=now + RETRY_SECONDS)
        return
    saved = _read()
    _adopt_stale_marks(saved)
    owed = _owed(saved)
    due = _due(pid, owed)
    checked = _list(saved, CHECKED_KEY)
    outputs = []
    for output, volumes in found.items():
        # Owed or never checked: muted only because this tool muted a game
        # before it closed, or before another output was used.
        left_over = _wanted(output, due) or output not in checked
        if left_over or not _is_muted(volumes):
            outputs.append(output)
            _set_mute(volumes, True)
            owed.pop(output, None)  # given back with this run's mute
        if output not in checked:
            checked.append(output)
    if ANY_OUTPUT in due:
        owed.pop(ANY_OUTPUT, None)
    _save_owed(saved, owed)
    saved[CHECKED_KEY] = checked[-MAX_OUTPUTS:]
    _held.update(pid=pid, outputs=outputs)
    _retry.update(pid=0, at=0.0)
    marks = saved.get(MUTED_KEY) if isinstance(saved.get(MUTED_KEY), dict) else {}
    marks[_session_key()] = {"pid": pid, "was_muted": not outputs, "outputs": outputs}
    saved[MUTED_KEY] = marks
    _write(saved)
    logger.info(
        f"game sound: muted the game (pid {pid}, on {_names(outputs)}, "
        f"muted before: {_names([output for output in found if output not in outputs])})"
    )


def restore() -> None:
    """Give the sound back now (run ended, setting off, tool closing).

    Nothing held: nothing to do; an owed unmute saved earlier stays saved.
    """
    with _lock:
        pid, outputs = _held["pid"], _held["outputs"]
        _held.update(pid=0, outputs=[])
        _retry.update(pid=0, at=0.0)
        if pid:
            _give_back(pid, outputs, time.time(), "mute ended")


def _give_back(pid: int, outputs: list, since: float, why: str) -> None:
    """Unmute the game this tool muted; what cannot be done now is owed."""
    left = _unmute(pid, outputs) if outputs else []
    _forget_mark(pid, left, since)
    if left:
        logger.info(
            f"game sound: {why}, game closed or output not in use "
            f"(pid {pid}, on {_names(left)}): sound back when it plays there again"
        )
    elif outputs:
        logger.info(f"game sound: {why}, sound back (pid {pid}, on {_names(outputs)})")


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


def _forget_mark(pid: int, left: list, since: float) -> None:
    """This session's game is not muted any more, except on ``left``: owed."""
    saved = _read()
    marks = saved.get(MUTED_KEY)
    if isinstance(marks, dict):
        marks.pop(_session_key(), None)
    if left:
        owed = _owed(saved)
        owed.update({output: {"pid": int(pid), "since": float(since)} for output in left})
        _save_owed(saved, owed)
        _owed_check["at"] = 0.0
    _write(saved)


def _adopt_stale_marks(saved: dict) -> bool:
    """Marks of another Windows session (桌面分身) whose game is gone (the
    clone logged off mid-run): its tool will not give the sound back, the next
    game opens muted.  Turned into owed unmutes here; True when any was."""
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
        owed = _owed(saved)
        owed.update({output: {"pid": pid, "since": 0.0} for output in _mark_outputs(mark)})
        _save_owed(saved, owed)
        changed = True
    return changed


def _pay_owed(pid: int, now: float) -> None:
    """The game is open with no run going: unmute it where that is owed."""
    if pid == _owed_check["pid"] and now < _owed_check["at"]:
        return
    _owed_check.update(pid=pid, at=now + RETRY_SECONDS)
    saved = _read()
    changed = _adopt_stale_marks(saved)
    owed = _owed(saved)
    due = _due(pid, owed)
    give_back = isinstance(saved.get(GIVE_BACK_KEY), list)
    done = _list(saved, GIVE_BACK_KEY)
    found = _volumes(pid) if due or give_back else {}
    for output, volumes in found.items():
        _owed_check["at"] = now + LOOK_AGAIN_SECONDS
        turned_off = give_back and output not in done
        if not turned_off and not _wanted(output, due):
            continue
        muted = _is_muted(volumes)
        if not _set_mute(volumes, False):
            continue  # still owed
        owed.pop(output, None)
        if ANY_OUTPUT in due:
            owed.pop(ANY_OUTPUT, None)
        if turned_off:
            done.append(output)
            saved[GIVE_BACK_KEY] = done[-MAX_OUTPUTS:]
        changed = True
        why = "setting turned off" if turned_off else "owed"
        logger.info(f"game sound: {why}, sound back (pid {pid}, on {_names([output])}, was muted {muted})")
    if changed:
        _save_owed(saved, owed)
        _write(saved)


def restore_left_over() -> None:
    """At start: a tool that closed mid-run left the game muted; unmute it."""
    with _lock:
        marks = _read().get(MUTED_KEY)
        mark = marks.get(_session_key()) if isinstance(marks, dict) else None
        if not isinstance(mark, dict):
            return
        try:
            pid = int(mark.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        # When a game that is gone closed is not known: since 0.
        _give_back(pid, _mark_outputs(mark), 0.0, "tool closed mid-run")
