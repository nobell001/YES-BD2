"""问题摘要: what a run looked like, for players to send the author (Leo 2026-10-09).

Players only talk to Leo in comments; they cannot send files and will not
dig for logs.  So each run (一键日常 / 一键周常 or a single task) leaves a
small record: what ran, where it stopped and why, the game window and screen
it ran on, the last log lines of that moment and, when something went wrong,
the game frame of that moment and a few small frames of the seconds before it
(差異化點子 8, Leo 2026-10-10 「做8」: the last frame alone often shows only
where it ended up, not how it got there).  The UI turns a record into a picture or a few
lines of text to paste, or a picture saved to the desktop.

Records live in ``screenshots/problem_report/<game day>/``; the last
``KEEP_DAYS`` game days are kept.  Nothing personal goes in: no account, no
Windows user name, no paths.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
from collections import deque
from datetime import datetime
from functools import wraps
from pathlib import Path

from ok import Logger
from ok.util.file import get_relative_path

from src.compat import ocr_memory
from src.compat.safe_json import write_text_atomic
from src.utils import image_io, player_fix
from src.utils.game_day import GAME_TZ
from src.utils.plain_text import DIAGNOSTIC_PREFIX, plain

logger = Logger.get_logger(__name__)

ROOT = ("screenshots", "problem_report")
KEEP_DAYS = 7
# And never more than this on disk, whatever happened in those days: the
# oldest records go first, each with its pictures and log (Leo 2026-12-16
# 「不要越存越多东西堆在用户的电脑上」).  About 60 problem records with their
# five 1920-wide frames each.
KEEP_BYTES = 100 * 1024 * 1024
# Log lines kept in memory for the record of the moment something went wrong.
RING_SIZE = 600
# Lines of a record (repeats folded into one).
LOG_LINES = 6
# A problem keeps more: the lines before the last one are often why (Leo
# 2026-11-05 「常常用戶log發過來也找不到原因」: 第18章 kept only the last
# fallback's line, not why the 艾琳 step before it failed).
PROBLEM_LOG_LINES = 12
# What each check read (its info_set: 「卡带选择页 OCR」, 「梦幻广场 0.612」),
# the last value of each, from this long before the problem.
READ_LINES = 12
READ_WINDOW = 120.0
READ_CHARS = 100
# A failure screenshot this soon after the stuck watch fired keeps its step.
STUCK_KEEP_SECONDS = 5.0
# Not readings: where the run is, already shown as 停在.
_NOT_READS = frozenset({"状态", "当前阶段"})
# Readings kept in memory, all threads (oldest dropped).
READS_KEPT = 400
# The whole run's log, kept beside its record as a text file (Leo
# 2026-11-05 「LOG應該要有更好的方式可以看完整的」): the summary keeps a few
# lines, the file every line of the run (the last this many).
FULL_LOG_LINES = 20000
# The steps (当前阶段) the run went through, kept in the record: the trail
# of how it got where it stopped, not just the last step.
STEP_LINES = 15
STEPS_KEPT = 400
# A line of the report: long enough for a run that skipped many cards to
# keep each reason (player 2026-10-19: cut off after 120 characters).
NOTE_CHARS = 320
FRAME_WIDTH = 1920
# The seconds before a problem: one frame every BEFORE_GAP seconds of the
# run, the last BEFORE_FRAMES of them saved with the problem.  As wide as the
# problem's own frame: at 480 the words on them could not be read in the
# 回报 zip (Leo 2026-12-16 「前五張解析度太低」).  Kept as JPEG bytes, so the
# five take about 1 MB in memory and on disk (4K game frames: 140-220 KB
# each), not 30 MB of raw pixels.
BEFORE_FRAMES = 5
BEFORE_GAP = 2.0
BEFORE_WIDTH = FRAME_WIDTH
BEFORE_QUALITY = 80
# A before-frame this close to the problem is the problem's own frame.
BEFORE_SKIP = 0.5
# Pictures of the parts a run left out (keep_skip_frame): at most this many a
# run, JPEG, about 200 KB each.  They are the record's own files, so KEEP_DAYS
# and KEEP_BYTES clear them with it.
SKIP_FRAMES = 12
# A frame a step gave up on this long ago is still the skip's own.
SKIP_GIVE_UP_SECONDS = 30.0
# ok-script's own line for every task.info_set call.
INFO_SET_PREFIX = "info_set "

# How a run ended, the words of run_report.
DONE = "done"
FAILED = "failed"
ABORTED = "aborted"
STOPPED = "stopped"
ERROR = "error"
# The 开跑前检查 stopped the run before anything was pressed (setup_check).
SETUP = "setup"
# Why a run ended by hand without a Stop: the tool was closed meanwhile.
TOOL_CLOSED_NOTE = "跑到一半关掉了工具"
PROBLEM_ENDS = (FAILED, ABORTED, STOPPED, ERROR)

ENDED_TEXT = {
    DONE: "全部完成",
    FAILED: "有项目失败",
    ABORTED: "中途停了",
    STOPPED: "手动停止",
    ERROR: "出错停了",
    SETUP: "没有开始跑",
}

_lock = threading.RLock()
_current: dict | None = None
_depth = threading.local()
_root_override: str | None = None
# (time, JPEG bytes of a frame) of the running record, oldest first.
_before: deque = deque(maxlen=BEFORE_FRAMES)
# (thread, task, key) -> (time, value): the last value each check read.
_reads: dict = {}


# ------------------------------------------------------------------ logs


class _Ring(logging.Handler):
    """The last log lines of the app (info and up), kept in memory."""

    def __init__(self):
        super().__init__(logging.INFO)
        self.lines: deque = deque(maxlen=RING_SIZE)

    def emit(self, record):
        try:
            message = record.getMessage()
        except Exception:
            return
        cleaned = _clean(message)
        # The whole run keeps every line, the diagnostics too (they are the
        # evidence); readings come from note_read as 「读到」 lines instead.
        if not cleaned.startswith(INFO_SET_PREFIX):
            _whole_add(record.created, record.levelno, message, record.thread)
        # ok-script logs every info_set as a line; a run going home after a
        # failure wrote enough of them that the summary kept only those and
        # lost the failure itself (YES-BD2 issue #5, 2026-10-09).
        if cleaned.startswith((INFO_SET_PREFIX, DIAGNOSTIC_PREFIX)):
            return
        self.lines.append((record.created, record.levelno, record.thread, message))


def _whole_add(at: float, level: int, message: str, thread: int | None = None) -> None:
    """One line of the run's full log (only lines of the run's own thread)."""
    current = _current
    if current is None:
        return
    if current.get("thread") != (threading.get_ident() if thread is None else thread):
        return
    whole = current.get("whole")
    if whole is not None:
        whole.append((at, level, message))


_ring: _Ring | None = None


def install_log_ring() -> None:
    global _ring
    if _ring is None:
        _ring = _Ring()
    _attach()
    _watch_frames()


def _attach() -> None:
    """Put the ring back on the "ok" logger: ok-script's config_logger replaces
    the logger's handlers when the app starts, which dropped it (Leo's 4K
    test, 10-09: the summary had no 最后 line)."""
    if _ring is None:
        return
    log = logging.getLogger("ok")
    if _ring not in log.handlers:
        log.addHandler(_ring)


def _clean(message: str) -> str:
    """'BaseBD2Task:每周跑图：开始' -> '每周跑图：开始'; the first line only."""
    text = str(message or "").strip().splitlines()[0] if message else ""
    head, sep, rest = text.partition(":")
    if sep and head and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head):
        text = rest
    return text.strip()


# A user name can have spaces; up to the next folder sign or quote.
# The drive letter is optional: _clean can cut 'C:' off a line that starts
# with the path (it reads as a 'logger:' prefix), and the name must still go.
_USER_FOLDER = re.compile(r"(?i)((?:\b[a-z]:)?[\\/]+users[\\/]+)[^\\/\"'\n]+")


def scrub(text: str) -> str:
    """No Windows user name in a record: 'C:\\Users\\<name>\\…' loses the name."""
    return _USER_FOLDER.sub(lambda m: m.group(1) + "<用户>", str(text or ""))


def _shape(text: str) -> str:
    """The line with its numbers blanked, so 'score 0.81' and 'score 0.79' fold."""
    return re.sub(r"\d+(?:\.\d+)?", "#", text)


def fold(lines: list[tuple[float, int, str]]) -> list[dict]:
    """Repeated lines (same words, other numbers) become one with a count.

    ``lines`` are (time, level, text) oldest first; a line repeats when it is
    the same as the one before, or as the one two before (a loop of two
    steps, like 'slide right' / 'slide left').
    """
    folded: list[dict] = []
    for at, level, text in lines:
        shape = _shape(text)
        for back in (1, 2):
            if len(folded) >= back and folded[-back]["shape"] == shape:
                entry = folded[-back]
                entry.update(at=at, text=text, level=max(entry["level"], level))
                entry["count"] += 1
                if back == 2:
                    folded.append(folded.pop(-2))
                break
        else:
            folded.append({"at": at, "level": level, "text": text, "shape": shape, "count": 1})
    return folded


def recent_lines(since: float | None, thread: int | None = None) -> list[tuple[float, int, str]]:
    """Log lines (time, level, text) since ``since`` from one thread, oldest first."""
    if _ring is None:
        return []
    found = []
    for at, level, ident, message in list(_ring.lines):
        if since is not None and at < since:
            continue
        if thread is not None and ident != thread:
            continue
        text = plain(scrub(_clean(message)))
        if text:
            found.append((at, level, text))
    return found


# ------------------------------------------------------------- readings


def note_read(task, key, value, now: float | None = None) -> None:
    """A task's info_set: what one check read, kept for the 问题摘要.

    Every page check writes what it saw (the OCR text, a picture's score) to
    the task's info; the summary showed none of it, so a player's record
    said where it stopped but not what each way of checking read.
    """
    name = str(key or "")
    if not name or name in _NOT_READS or _current is None:
        return
    try:
        text = plain(scrub(str(value)))
    except Exception:
        return
    text = " ".join(text.split())[:READ_CHARS]
    if not text or text == "-":
        return
    now = time.time() if now is None else now
    where = (threading.get_ident(), str(getattr(task, "name", "") or ""), name)
    with _lock:
        last = _reads.pop(where, None)  # re-inserted last: the oldest go first
        _reads[where] = (now, text)
        while len(_reads) > READS_KEPT:
            _reads.pop(next(iter(_reads)))
    # Every new value in the full log (a repeat of the same value is not).
    if last is None or last[1] != text:
        _whole_add(now, logging.INFO, f"读到 {name}：{text}")


def _readings(current: dict, task_name: str, until: float) -> list[dict]:
    """The last value of each check this task read just before ``until``, oldest first."""
    since = max(float(current.get("started") or 0), until - READ_WINDOW)
    thread = current.get("thread")
    with _lock:
        found = [
            {"at": at, "key": key, "text": text}
            for (ident, task, key), (at, text) in _reads.items()
            if ident == thread and task == task_name and since <= at <= until + 0.5
        ]
    found.sort(key=lambda entry: entry["at"])
    return found[-READ_LINES:]


def last_check(task, within: float = READ_WINDOW, now: float | None = None) -> tuple[str, str] | None:
    """(check, what it read) of the last check this task made on this thread.

    Where a run really stopped (Leo 2026-11-09 「報告要寫出真正卡在哪」): a
    player's 活动每日战斗 said only 「卡在「启动活动每日战斗」」, its task
    status, because no 当前阶段 was set yet; the check it was making when
    it stuck (「活动页 OCR」 and what it read) names the screen it waited for.
    """
    now = time.time() if now is None else now
    name = str(getattr(task, "name", "") or "")
    thread = threading.get_ident()
    best = None
    with _lock:
        for (ident, task_name, key), (at, text) in _reads.items():
            if ident != thread or task_name != name or at < now - within:
                continue
            if best is None or at >= best[0]:
                best = (at, key, text)
    return None if best is None else (best[1], best[2])


def check_place(key: str) -> str:
    """「活动页 OCR」 -> 「活动页」: the screen or thing a check looks at."""
    text = re.sub(r"\s*(OCR|关键字|关键词|分数|亮度p95)$", "", str(key or "").strip(), flags=re.I)
    return text.strip() or str(key or "").strip()


def note_stuck(task, step: str = "", now: float | None = None) -> None:
    """The stuck watch fired: keep this very moment (frame, reads, step).

    The record used to be taken after the Esc and the trip home, so its
    frame, its 读到 and its 停在 showed 主页 (player v0.3.5 2026-11-09:
    读到 主页亮度p95, 停在 启动活动每日战斗).  The last frame already seen is
    used: a new look would raise the watch again.
    """
    note_give_up(task, _last_frame(getattr(task, "executor", None)), now)
    step = plain(scrub(str(step or ""))).strip()[:READ_CHARS]
    with _lock:
        kept = _current.get("give_up") if _current is not None else None
        if kept is not None and kept.get("task") == str(getattr(task, "name", "") or ""):
            kept["stuck"] = True
            if step:
                kept["stage"] = step


# ------------------------------------------------------------- the screen


def environment(executor) -> dict:
    """Game window, screen and tool facts for the record (best effort)."""
    info: dict = {}
    try:
        from src.config import config

        info["version"] = str(config.get("version") or "")
    except Exception:
        info["version"] = ""
    try:
        from src.utils.game_size import current_size

        size = current_size(executor)
    except Exception:
        size = None
    if size:
        info["game_size"] = [int(size[0]), int(size[1])]
    manager = getattr(executor, "device_manager", None)
    window = getattr(manager, "hwnd_window", None)
    hwnd = int(getattr(window, "hwnd", 0) or 0)
    scaling = getattr(window, "scaling", None)
    if isinstance(scaling, (int, float)) and scaling > 0:
        info["scaling"] = round(float(scaling) * 100)
    if hwnd:
        info.update(_window_facts(hwnd))
        try:
            from src.capture.hdr_wgc import display_hdr_white

            hdr, _white, detail = display_hdr_white(hwnd)
            if "failed" not in detail and "no display" not in detail:
                info["hdr"] = bool(hdr)
        except Exception:
            pass
    try:
        from src.utils import fps_tools

        tools = fps_tools.running()
        if tools:
            info["fps_tools"] = tools
    except Exception:
        pass
    try:
        from src.utils import clone_desktop

        info["clone"] = bool(clone_desktop.in_clone())
    except Exception:
        pass
    try:
        from src.ui.shell.settings import LANGUAGE_LABELS, language_mode

        mode = language_mode()
        if mode and mode != "auto":
            info["ui_language"] = LANGUAGE_LABELS.get(mode, mode)
    except Exception:
        pass
    # The game client, so whoever reads the report knows it ran on 繁中 or
    # English.
    try:
        from src.utils import game_language

        label = game_language.client_label()
        if label:
            info["game_language"] = label
    except Exception:
        pass
    return info


def _window_facts(hwnd: int) -> dict:
    """窗口化 / 无边框 / 全屏 and the monitor's size (Windows only)."""
    try:
        import win32api
        import win32con
        import win32gui
    except Exception:
        return {}
    facts: dict = {}
    try:
        style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
        monitor = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
        left, top, right, bottom = win32api.GetMonitorInfo(monitor)["Monitor"]
        facts["monitor"] = [right - left, bottom - top]
        client = win32gui.GetClientRect(hwnd)
        width, height = client[2] - client[0], client[3] - client[1]
        if style & win32con.WS_CAPTION:
            facts["window_mode"] = "窗口化"
        elif (width, height) == (right - left, bottom - top):
            facts["window_mode"] = "全屏"
        else:
            facts["window_mode"] = "无边框"
    except Exception:
        pass
    return facts


def _last_frame(executor):
    """The last game frame the tool saw, without waiting for a new one."""
    frame = getattr(executor, "_frame", None)
    if frame is not None:
        return frame
    try:
        method = getattr(getattr(executor, "device_manager", None), "capture_method", None)
        return method.get_frame() if method is not None else None
    except Exception:
        return None


_WATCH_MARKER = "_bd2_problem_report_frames"


def _watch_frames() -> None:
    """Every frame a task waits for also goes to note_frame (once)."""
    try:
        from ok.task.TaskExecutor import TaskExecutor
    except Exception:
        return
    original = TaskExecutor.next_frame
    if getattr(original, _WATCH_MARKER, False):
        return

    @wraps(original)
    def next_frame_noted(self, *args, **kwargs):
        frame = original(self, *args, **kwargs)
        if frame is not None and _current is not None:
            note_frame(frame)
        return frame

    setattr(next_frame_noted, _WATCH_MARKER, True)
    TaskExecutor.next_frame = next_frame_noted


def note_frame(frame, now: float | None = None) -> None:
    """Keep a JPEG copy of a frame of the running record, one per BEFORE_GAP."""
    if _current is None:
        return
    now = time.time() if now is None else now
    if _before and now - _before[-1][0] < BEFORE_GAP:
        return
    kept = _jpeg(frame)
    if kept is None:
        return
    with _lock:
        if _current is not None:
            _before.append((now, kept))


def _jpeg(frame) -> bytes | None:
    """A frame as JPEG bytes, at most BEFORE_WIDTH wide; None when it fails
    (a copy that fails must never break the run)."""
    try:
        import cv2

        height, width = frame.shape[:2]
        if width <= 0 or height <= 0:
            return None
        if width > BEFORE_WIDTH:
            small = cv2.resize(
                frame, (BEFORE_WIDTH, max(1, round(height * BEFORE_WIDTH / width))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            small = frame.copy()
        if small.ndim == 3 and small.shape[2] == 4:
            small = cv2.cvtColor(small, cv2.COLOR_BGRA2BGR)
        ok, encoded = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, BEFORE_QUALITY])
        return encoded.tobytes() if ok else None
    except Exception:
        return None


def last_screen():
    """The last watched frame as ``keep_skip_frame`` takes it, for a skip told
    only after its screen was left; None outside a run."""
    with _lock:
        return _before[-1] if _current is not None and _before else None


def keep_skip_frame(note: str, frame=None, *, own: bool = False, now: float | None = None) -> None:
    """Keep the screen of a part that was left out, with why (``note``).

    Leo 2026-12-30 「就跳過提醒」「而且一定要截圖」「不只這個 其他也是」: in every
    feature.  YES-BD2 #206: the rice was skipped over a grey 确认 and the
    report had no picture of it, so nobody could tell whether the stages were
    really locked.

    ``frame``: a game frame, or ``last_screen()`` taken before the screen was
    left.  None = the frame a step just gave up on (it may have gone home
    since), else the last watched one.  Saved when the run ends with the note
    still on its rows; ``own`` ones, which no row carries, always.
    """
    note = str(note or "").strip()
    if _current is None or not note:
        return
    now = time.time() if now is None else now
    with _lock:
        current = _current
        if current is None or current.get("thread") != threading.get_ident():
            return
        kept = current.setdefault("skip_frames", [])
        if len(kept) >= SKIP_FRAMES or any(item["note"] == note for item in kept):
            return
        if frame is None:
            left = current.get("give_up")
            if left is not None and 0 <= now - left["at"] <= SKIP_GIVE_UP_SECONDS:
                now, frame = left["at"], left["frame"]
            elif _before:
                frame = _before[-1]
    if isinstance(frame, tuple):
        now, raw = frame
    else:
        raw = _jpeg(frame)
    if raw is None:
        return
    with _lock:
        kept.append({"at": now, "note": note, "jpeg": raw, "own": own})


def forget_skip_frames(about: str = "") -> None:
    """The part (a note starting with ``about``; "" = the whole item) is done
    again: its ``own`` pictures go, the new try leaves its own."""
    from src.tasks import run_report

    since = run_report.current_started()
    with _lock:
        if _current is None or _current.get("thread") != threading.get_ident():
            return
        _current["skip_frames"] = [
            item for item in _current.get("skip_frames") or []
            if not (item["own"] and item["note"].startswith(about) and item["at"] >= since)
        ]


def note_give_up(task, frame, now: float | None = None) -> None:
    """A task gave up a step (``_save_flow_diagnostic``): keep that screen.

    The problem itself is noted after the task went home, so its frame
    showed the home page (a player's 圣石洞穴 问题摘要, 2026-10-10).  If this
    task's run fails, the record shows this screen and the seconds before it.
    """
    if _current is None or frame is None:
        return
    now = time.time() if now is None else now
    try:
        import cv2

        height, width = frame.shape[:2]
        if width > FRAME_WIDTH:  # what _save_frame keeps anyway
            kept = cv2.resize(
                frame, (FRAME_WIDTH, round(height * FRAME_WIDTH / width)),
                interpolation=cv2.INTER_AREA,
            )
        else:
            kept = frame.copy()
    except Exception:
        return  # a copy that fails must never break the run
    with _lock:
        current = _current
        if current is None or current.get("thread") != threading.get_ident():
            return  # another thread's task (a trigger) is not this run
        earlier = current.get("give_up") or {}
        stuck_stage = ""
        if (
            earlier.get("stuck")
            and earlier.get("task") == str(getattr(task, "name", "") or "")
            and now - float(earlier.get("at") or 0) <= STUCK_KEEP_SECONDS
        ):
            # The failure screenshot right after the stuck watch fired: the
            # step it stuck on stays the step (note_stuck).
            stuck_stage = str(earlier.get("stage") or "")
        current["give_up"] = {
            "at": now,
            "task": str(getattr(task, "name", "") or ""),
            "frame": kept,
            "before": [(at, small) for at, small in _before if at <= now - BEFORE_SKIP],
            "logs": _logs(current, now, PROBLEM_LOG_LINES),
            "reads": _readings(current, str(getattr(task, "name", "") or ""), now),
            "steps": _steps(current, now),
            # Where it was then: after the trip home 当前阶段 may have moved on.
            "stage": stuck_stage or _stage(task),
            "stuck": bool(stuck_stage),
            # Not yet followed by the trip home (note_leaving_step).
            "recovered": False,
        }


def note_skip(task, frame, now: float | None = None, note: str = "") -> None:
    """A task skipped a part and went on (跑图 skips a card): keep that screen.

    The run's record was taken at its end, so a skipped card showed a later
    card's last screen and lines (player v0.2.11 2026-10-23: 第11章 回主城失败
    under 第14章's frame).  Only the first skip of a run is kept; a give-up
    noted later (note_give_up) still wins.  With ``note`` (which part, why)
    every one keeps its own picture (keep_skip_frame).
    """
    if _current is None or frame is None:
        return
    keep_skip_frame(note, frame, own=True, now=now)
    now = time.time() if now is None else now
    try:
        import cv2

        height, width = frame.shape[:2]
        if width > FRAME_WIDTH:
            kept = cv2.resize(
                frame, (FRAME_WIDTH, round(height * FRAME_WIDTH / width)),
                interpolation=cv2.INTER_AREA,
            )
        else:
            kept = frame.copy()
    except Exception:
        return  # a copy that fails must never break the run
    with _lock:
        current = _current
        if current is None or current.get("thread") != threading.get_ident():
            return
        if current.get("skip") is not None:
            return
        current["skip"] = {
            "at": now,
            "task": str(getattr(task, "name", "") or ""),
            "frame": kept,
            "before": [(at, small) for at, small in _before if at <= now - BEFORE_SKIP],
            "logs": _logs(current, now, PROBLEM_LOG_LINES),
            "reads": _readings(current, str(getattr(task, "name", "") or ""), now),
            "steps": _steps(current, now),
        }


def forget_skip() -> None:
    """The skipped part is tried again: its own outcome is what counts."""
    with _lock:
        if _current is not None and _current.get("thread") == threading.get_ident():
            _current.pop("skip", None)


def note_leaving_step(task, frame, now: float | None = None) -> None:
    """The task starts going home from a screen that is not home: keep it.

    Most failures go home first and say why after (a 认不准就不按 retry from
    主城, a task's own return), so the record's frame and the seconds before
    it showed the way home, not the step that failed (下一批 #2, the gap
    #142 left).  A give-up just noted for this task keeps its own frame:
    this trip home is its recovery.  Dropped again once the task goes on to
    another step (note_stage).
    """
    if _current is None or frame is None:
        return
    with _lock:  # re-entrant: note_give_up takes it too
        current = _current
        if current is None or current.get("thread") != threading.get_ident():
            return
        kept = current.get("give_up")
        if not (
            kept is not None
            and kept.get("task") == str(getattr(task, "name", "") or "")
            and not kept.get("recovered")
        ):
            note_give_up(task, frame, now)
            kept = current.get("give_up")
        if kept is not None:
            kept["recovered"] = True


def note_stage(task, value=None, now: float | None = None) -> None:
    """The task set a new 当前阶段: a trip home before it is not where it stops.

    The step also goes on the run's trail (``steps``), so a record shows how
    the run got where it stopped, not only its last step.
    """
    if _current is None:
        return
    now = time.time() if now is None else now
    name = str(getattr(task, "name", "") or "")
    step = ""
    if value is not None:
        step = plain(scrub(str(value))).strip()
        if name and step.startswith(name):
            step = step[len(name):].lstrip("：: ")
        step = " ".join(step.split()).rstrip("。.")[:READ_CHARS]
    with _lock:
        current = _current
        if current is None or current.get("thread") != threading.get_ident():
            return
        steps = current.get("steps")
        if step and step != "-" and steps is not None:
            if not steps or steps[-1]["task"] != name or steps[-1]["text"] != step:
                steps.append({"at": now, "task": name, "text": step})
                _whole_add(now, logging.INFO, f"步骤 {name}：{step}")
        kept = current.get("give_up")
        if (
            kept is not None
            and kept.get("recovered")
            and kept.get("task") == str(getattr(task, "name", "") or "")
        ):
            current.pop("give_up", None)


# ------------------------------------------------------------------ files


def set_root(path: str | None) -> None:
    """Keep the records somewhere else (tests); None restores the default."""
    global _root_override
    _root_override = path


def root() -> Path:
    if _root_override:
        return Path(_root_override)
    from src.utils import test_run

    if test_run.active():
        return test_run.scratch().joinpath(*ROOT)
    return Path(get_relative_path(*ROOT))


def _day_key(ts: float) -> str:
    from src.tasks.run_report import game_day_key

    return game_day_key(ts)


def _stamp(ts: float) -> str:
    moment = datetime.fromtimestamp(ts, tz=GAME_TZ)
    return moment.strftime("%H%M%S") + f"-{int(ts * 1000) % 1000:03d}"


def _frame_file(ts: float, suffix: str) -> Path:
    folder = root() / _day_key(ts)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{_stamp(ts)}{suffix}.jpg"


def _save_jpeg(raw: bytes, ts: float, suffix: str) -> str:
    """Write a frame already kept as JPEG bytes (note_frame)."""
    try:
        path = _frame_file(ts, suffix)
        path.write_bytes(raw)
        return path.name
    except Exception as exc:
        logger.error(f"problem report frame failed: {exc}")
    return ""


def _save_frame(frame, ts: float, suffix: str = "", quality: int = 88) -> str:
    try:
        import cv2

        height, width = frame.shape[:2]
        if width > FRAME_WIDTH:
            frame = cv2.resize(
                frame, (FRAME_WIDTH, round(height * FRAME_WIDTH / width)),
                interpolation=cv2.INTER_AREA,
            )
        if frame.ndim == 3 and frame.shape[2] == 4:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        path = _frame_file(ts, suffix)
        if image_io.write(path, frame, [cv2.IMWRITE_JPEG_QUALITY, quality]):
            return path.name
    except Exception as exc:
        logger.error(f"problem report frame failed: {exc}")
    return ""


def _prune() -> None:
    try:
        days = sorted(p for p in root().iterdir() if p.is_dir())
    except OSError:
        return
    for old in days[:-KEEP_DAYS]:
        shutil.rmtree(old, ignore_errors=True)
    _trim_to_size()
    _drop_empty_days(root())


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _trim_to_size(limit: int | None = None) -> None:
    """Oldest records out (json, log and pictures) until the folder fits ``limit``.

    The newest record always stays: it is the one just written.
    """
    limit = KEEP_BYTES if limit is None else limit
    try:
        files = [path for path in root().glob("*/*") if path.is_file()]
    except OSError:
        return
    total = sum(_size(path) for path in files)
    if total <= limit:
        return
    # Day folders are named by game day and records by time: name order is age.
    for path in sorted(root().glob("*/*.json"))[:-1]:
        if total <= limit:
            break
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = {}
        names = [path.name]
        if isinstance(record, dict):
            names += [str(record.get("log_file") or "")] + _frame_files(record)
        for name in names:
            if not name:
                continue
            other = path.parent / Path(name).name
            size = _size(other)
            try:
                other.unlink()
                total -= size
            except OSError:
                pass


def _drop_empty_days(folder: Path) -> None:
    """Day folders left empty (ok's 7-day clean-up removes files, not
    folders; 2K 2026-12-16 had 7 of them) go too."""
    try:
        days = [day for day in folder.iterdir() if day.is_dir()]
    except OSError:
        return
    for day in days:
        try:
            if not any(day.iterdir()):
                day.rmdir()
        except OSError:
            pass


def _write(record: dict, whole=()) -> str | None:
    return save_outside_record(record, full_log_text(whole) if whole else "")


def save_outside_record(record: dict, text: str = "") -> str | None:
    """Write ``record`` with ``text`` as its full log (the 完整记录).  Also for
    a record made outside a run: run_alive's run the tool did not live to
    finish."""
    try:
        folder = root() / _day_key(record["finished"])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{_stamp(record['finished'])}.json"
        if text:
            log = path.with_name(f"{path.stem}-log.txt")
            log.write_text(text + "\n", encoding="utf-8")
            record["log_file"] = log.name
        write_text_atomic(path, json.dumps(record, ensure_ascii=False, indent=1))
        _prune()
        return str(path)
    except Exception as exc:
        logger.error(f"save problem report failed: {exc}")
        return None


# The same problem again within this many seconds updates the last record
# instead of adding one (a task the tool retries must not fill the page).
REPEAT_SECONDS = 120
_last_written: dict = {}
# Leo's first 4K test build (10-09) saved 自动登录游戏's every-second checks.
OLD_TRIGGER_LABELS = {"自动登录游戏"}


def _repeat_key(record: dict) -> tuple:
    problem = record.get("problem") or {}
    return (record.get("label"), record.get("ended"), problem.get("task"), problem.get("stage"))


def _save(record: dict, whole=()) -> str | None:
    """Write the record, or fold it into the last one when it is a quick repeat."""
    with _lock:
        last = dict(_last_written)
    key = _repeat_key(record)
    path = last.get("path")
    if (
        path
        and last.get("key") == key
        and 0 <= float(record["finished"]) - float(last.get("finished") or 0) <= REPEAT_SECONDS
    ):
        try:
            earlier = json.loads(Path(path).read_text(encoding="utf-8"))
            earlier["repeats"] = int(earlier.get("repeats") or 1) + 1
            earlier["finished"] = record["finished"]
            write_text_atomic(
                Path(path), json.dumps(earlier, ensure_ascii=False, indent=1)
            )
            for name in _frame_files(record):
                (Path(path).parent / name).unlink(missing_ok=True)
            with _lock:
                _last_written["finished"] = record["finished"]
            return path
        except (OSError, ValueError):
            pass  # the earlier file is gone: write a new one
    saved = _write(record, whole)
    with _lock:
        _last_written.clear()
        if saved:
            _last_written.update(key=key, path=saved, finished=record["finished"])
    return saved


def _frame_files(record: dict) -> list[str]:
    """The image files a record saved: its problem's frame, the ones before,
    and those of the parts left out."""
    problem = record.get("problem") or {}
    names = [problem.get("frame")]
    names += [item.get("file") for item in problem.get("before") or [] if isinstance(item, dict)]
    names += [item.get("file") for item in record.get("skip_frames") or [] if isinstance(item, dict)]
    return [str(name) for name in names if name]


def is_trigger(task) -> bool:
    """A task the executor runs by itself every second (自动登录游戏), not one
    the player started: it keeps no record."""
    try:
        from ok import TriggerTask

        if isinstance(task, TriggerTask):
            return True
    except ImportError:
        pass
    if getattr(type(task), "runs_by_itself", False):
        return True
    executor = getattr(task, "executor", None)
    return any(other is task for other in (getattr(executor, "trigger_tasks", None) or []))


def records(limit: int = 60) -> list[dict]:
    """Saved records, newest first; each has ``path`` and, if any, ``frame_path``."""
    found = []
    try:
        files = sorted(root().glob("*/*.json"), reverse=True)
    except OSError:
        return []
    for path in files[: limit * 2]:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(record, dict) or not record.get("finished"):
            continue
        if record.get("label") in OLD_TRIGGER_LABELS:
            continue  # written by the first test build; not a run anyone started
        record["path"] = str(path)
        problem = record.get("problem") or {}
        frame = problem.get("frame")
        if frame:
            record["frame_path"] = str(path.parent / frame)
        if record.get("log_file"):
            record["log_path"] = str(path.parent / record["log_file"])
        before = [
            {"at": item.get("at"), "path": str(path.parent / item["file"])}
            for item in problem.get("before") or []
            if isinstance(item, dict) and item.get("file")
        ]
        if before:
            record["before_paths"] = before
        skips = [
            {"path": str(path.parent / item["file"]), "note": str(item.get("note") or "")}
            for item in record.get("skip_frames") or []
            if isinstance(item, dict) and item.get("file")
        ]
        if skips:
            record["skip_paths"] = skips
        found.append(record)
    found.sort(key=lambda r: r.get("finished") or 0, reverse=True)
    return found[:limit]


def find(label: str | None, finished: float | None) -> dict | None:
    """The record of the run that ended at ``finished`` (a batch summary)."""
    if not finished:
        return None
    for record in records(20):
        if abs(float(record.get("finished") or 0) - float(finished)) <= 5 and (
            not label or record.get("label") == label
        ):
            return record
    return None


# --------------------------------------------------------------- the run


def depth() -> int:
    return getattr(_depth, "value", 0)


class run_scope:
    """``with run_scope(task):`` around a task's run; the outermost one keeps a record.

    Only in the app (the log ring installed) and only for ``keep`` runs: a
    trigger task or a test double never writes one.
    """

    def __init__(self, task, keep: bool = True):
        self.task = task
        self.keep = keep
        self.outer = False
        # What the task's run returned (set by the caller), for a single run.
        self.result = None
        # How it ended when the caller knows better than the result (SETUP).
        self.ended = None
        self.marked = False

    def _mark_alone(self) -> None:
        """A task run on its own is marked while it runs, as a batch is: the
        tool or the PC going away mid-run is told at the next start (YES-BD2
        #172)."""
        if getattr(self.task, "child_tasks", None):
            return  # the batch's own report is the mark
        try:
            from src.tasks import run_alive

            self.marked = run_alive.begin_single(str(getattr(self.task, "name", "") or ""))
        except Exception as exc:  # never let the mark break a run
            logger.error(f"run mark failed: {exc}")

    def __enter__(self):
        self.outer = depth() == 0 and self.keep and _ring is not None
        _depth.value = depth() + 1
        if self.outer:
            _attach()
            begin(self.task)
            self._mark_alone()
        elif depth() > 1:
            _forget_give_up()  # the next task of a batch starts clean
        return self

    def __exit__(self, kind, error, _trace):
        _depth.value = max(0, depth() - 1)
        if not self.outer:
            return False
        ocr_memory.drop_after_run(self.task)
        if self.marked:
            from src.tasks import run_alive

            run_alive.clear()
        from ok.task.exceptions import FinishedException, TaskDisabledException

        if kind is not None and issubclass(kind, FinishedException):
            _drop()
            return False
        if kind is not None and issubclass(kind, TaskDisabledException):
            end(self.task, STOPPED)
        elif kind is not None and issubclass(kind, SystemExit):
            # ok-script leaves the run by sys.exit(0) when the tool closes: the
            # player closed it, nothing broke (YES-BD2 #209: a paused 推剧情,
            # the tool closed, told as 「出错停了 · 0」 with the report button).
            end(self.task, STOPPED, TOOL_CLOSED_NOTE)
        elif kind is not None:
            end(self.task, ERROR, str(error or ""))
        else:
            end(self.task, self.ended, ok=self.result is not False)
        return False


def begin(task) -> None:
    global _current
    with _lock:
        _before.clear()
        _current = {
            "label": str(getattr(task, "name", "") or ""),
            "started": time.time(),
            "thread": threading.get_ident(),
            "problem": None,
            # Every log line of the run (the ring keeps only the last few hundred).
            "whole": deque(maxlen=FULL_LOG_LINES),
            # Every 当前阶段 of the run, oldest first.
            "steps": deque(maxlen=STEPS_KEPT),
        }


def forget_give_up() -> None:
    """The task starts over from 主页: an earlier give-up is not where it stopped."""
    _forget_give_up()


def _forget_give_up() -> None:
    with _lock:
        if _current is not None and _current.get("thread") == threading.get_ident():
            _current.pop("give_up", None)


def _drop() -> None:
    global _current
    with _lock:
        _current = None
        _before.clear()


def note_problem(task, how: str, note: str = "") -> None:
    """A task inside the run failed, threw or was stopped: keep that moment.

    Only the first problem of a run is kept (a later one is often the
    recovery after it).
    """
    with _lock:
        current = _current
        if current is None or current.get("problem") is not None:
            return
        try:
            current["problem"] = _capture(task, how, note, current)
        except Exception as exc:  # never let the record break a run
            logger.error(f"problem report note failed: {exc}")


def _stage(task) -> str:
    try:
        from src.tasks.BaseBD2Task import task_info_snapshot

        info = task_info_snapshot(task)
    except Exception:
        return ""
    name = str(getattr(task, "name", "") or "")
    for key in ("当前阶段", "状态"):
        text = str(info.get(key) or "").strip()
        if text and text != "-":
            if name and text.startswith(name):
                text = text[len(name):].lstrip("：: ")
            return plain(text).rstrip("。.")[:60]
    return ""


def _capture(task, how: str, note: str, current: dict) -> dict:
    now = time.time()
    executor = getattr(task, "executor", None)
    name = str(getattr(task, "name", "") or "")
    give_up = current.get("give_up") if how == "fail" else None
    if give_up is not None and give_up.get("task") != name:
        give_up = None
    if give_up is None and how == "fail":
        skip = current.get("skip")
        if skip is not None and skip.get("task") == name:
            give_up = skip
    problem = {
        "at": give_up["at"] if give_up is not None else now,
        "how": how,
        "task": name,
        "stage": (give_up or {}).get("stage") or _stage(task),
        "note": plain(scrub(note))[:NOTE_CHARS],
        "env": environment(executor),
        "logs": (give_up or {}).get("logs") or _logs(current, now, PROBLEM_LOG_LINES),
        "reads": (give_up or {}).get("reads") or _readings(current, name, now),
        "steps": (give_up or {}).get("steps") or _steps(current, now),
    }
    frame = give_up["frame"] if give_up is not None else _last_frame(executor)
    if frame is not None:
        problem["frame"] = _save_frame(frame, now)
    if how != "stop":  # the player pressed stop: they saw it themselves
        before = _save_before(now, give_up["before"] if give_up is not None else None)
        if before:
            problem["before"] = before
    return problem


def _save_before(now: float, frames: list | None = None) -> list[dict]:
    """The frames of the seconds before ``now`` (or ``frames``), saved next to the record."""
    if frames is None:
        with _lock:
            frames = [(at, small) for at, small in _before if at <= now - BEFORE_SKIP]
    saved = []
    for index, (at, kept) in enumerate(frames, start=1):
        if isinstance(kept, (bytes, bytearray)):
            name = _save_jpeg(bytes(kept), now, suffix=f"-b{index}")
        else:
            name = _save_frame(kept, now, suffix=f"-b{index}", quality=BEFORE_QUALITY)
        if name:
            saved.append({"at": at, "file": name})
    return saved


def _steps(current: dict, until: float) -> list[dict]:
    """The last steps of the run up to ``until``, oldest first."""
    with _lock:
        found = [dict(step) for step in current.get("steps") or () if step["at"] <= until + 0.5]
    return found[-STEP_LINES:]


def keep_fix(text: str) -> None:
    """A 【需要你处理】 line that holds for the whole run (the game's size):
    every problem of the run keeps it, however long ago it was logged; ""
    when it no longer holds."""
    with _lock:
        if _current is not None:
            _current["standing_fix"] = str(text or "")


def _logs(current: dict, until: float, count: int = LOG_LINES) -> list[dict]:
    lines = [
        line for line in recent_lines(current.get("started"), current.get("thread"))
        if line[0] <= until + 0.5
    ]
    folded = fold(lines)[-count:]
    kept = [
        {"at": entry["at"], "level": entry["level"], "text": entry["text"][:NOTE_CHARS],
         "count": entry["count"]}
        for entry in folded
    ]
    standing = str(current.get("standing_fix") or "")[:NOTE_CHARS]
    if standing and not any(entry["text"].endswith(standing) for entry in kept):
        at = float(current.get("started") or until)
        kept.insert(0, {"at": at, "level": logging.WARNING, "text": standing, "count": 1})
    return kept


def _fixes_of_done_run(report: dict | None, current: dict, now: float) -> list[dict]:
    """The 【需要你处理】 notes of a run that ended well: a part left out
    because of the player's own setup is no failure, so nothing said it.

    YES-BD2 #206 (12-30): every 史莱姆 day the rice stayed unused, its note
    was in the run's own rows only, and the 问题摘要 read 「全部完成 · 没有
    失败」 -- the player never learnt why.  Read from the rows' notes (what
    the 结算 shows): a try that was done again and worked left none there."""
    found = []
    for name, note in _row_notes(report, current, now):
        for part in note.split(player_fix.PREFIX)[1:]:
            text = f"{player_fix.PREFIX}{part.strip('，')}"
            text = plain(f"{name}：{text}" if name else text)[:NOTE_CHARS]
            if not any(entry["text"] == text for entry in found):
                found.append({"at": now, "level": logging.WARNING, "text": text, "count": 1})
    return found


def _row_notes(report: dict | None, current: dict, now: float) -> list[tuple[str, str]]:
    """(item, note) of the run's rows; a single run's own notes without rows."""
    if report:
        return [(str(row.get("name") or ""), str(row.get("note") or "")) for row in report.get("rows") or []]
    from src.tasks import run_report

    return [("", run_report.loose_note(current.get("started"), now))]


def _save_skip_frames(report: dict | None, current: dict, now: float) -> list[dict]:
    """The kept pictures whose note still stands at the end, saved."""
    notes = [note for _name, note in _row_notes(report, current, now)]
    saved = []
    for item in current.get("skip_frames") or []:
        if item["own"] or any(item["note"] in note for note in notes):
            name = _save_jpeg(item["jpeg"], now, suffix=f"-s{len(saved) + 1}")
            if name:
                note = plain(scrub(player_fix.strip(item["note"])))[:NOTE_CHARS]
                saved.append({"at": item["at"], "file": name, "note": note})
    return saved


def end(task, ended: str | None, error: str = "", ok: bool = True) -> dict | None:
    """Close the run's record and save it; ``ended`` None reads it from the run."""
    global _current
    with _lock:
        current = _current
        _current = None
    if current is None:
        return None
    try:
        return _end(task, current, ended, error, ok)
    except Exception as exc:  # never let the record break a run
        logger.error(f"problem report failed: {exc}")
        return None
    finally:
        with _lock:
            if _current is None:
                _before.clear()


def _end(task, current: dict, ended: str | None, error: str, ok: bool) -> dict:
    now = time.time()
    record = {
        "label": current["label"],
        "started": current["started"],
        "finished": now,
        "problem": current.get("problem"),
    }
    whole = list(current.get("whole") or ())
    report = None
    if getattr(task, "child_tasks", None):
        try:
            from src.tasks import run_report

            report = run_report.load(current["label"])
        except Exception:
            report = None
        if report and abs(float(report.get("finished") or 0) - now) > 30:
            report = None  # an older run's report
    if report:
        record["finished"] = float(report.get("finished") or now)
        rows = report.get("rows") or []
        record["counts"] = {
            state: sum(1 for row in rows if row.get("state") == state)
            for state in ("done", "skip", "fail")
        }
        ended = ended if ended in (STOPPED, ERROR) else report.get("ended") or ended
        if record["problem"] is None:
            row = _problem_row(rows)
            if row is not None and ended in PROBLEM_ENDS:
                record["problem"] = _capture(task, "fail", "", current)
                record["problem"]["task"] = str(row.get("name") or "")
                record["problem"]["note"] = plain(str(row.get("note") or ""))
        elif rows:
            row = next(
                (r for r in rows if r.get("name") == record["problem"].get("task")), None
            )
            if row is not None and row.get("note") and not record["problem"].get("note"):
                record["problem"]["note"] = plain(str(row["note"]))
    if ended is None:
        ended = DONE if ok else FAILED
    record["ended"] = ended
    if ended in PROBLEM_ENDS and record["problem"] is None:
        how = {STOPPED: "stop", ERROR: "error"}.get(ended, "fail")
        record["problem"] = _capture(task, how, error, current)
    if record["problem"] is None:
        # A run that went fine still keeps its screen facts and last lines
        # (「没失败但觉得不对劲」), without a frame.
        record["env"] = environment(getattr(task, "executor", None))
        record["logs"] = _fixes_of_done_run(report, current, now) + _logs(current, now)
    skip_frames = _save_skip_frames(report, current, now)
    if skip_frames:
        record["skip_frames"] = skip_frames
    _save(record, whole)
    return record


def full_log_text(lines) -> str:
    """The run's log lines as text, one per line, with no account or user name."""
    out = []
    for at, level, message in lines:
        text = plain(_clean(scrub(message)))
        if not text:
            continue
        mark = "!" if level >= logging.WARNING else " "
        out.append(f"{datetime.fromtimestamp(at):%H:%M:%S}{mark} {text}")
    return "\n".join(out)


def _problem_row(rows: list[dict]) -> dict | None:
    for row in rows:
        if row.get("state") == "fail":
            return row
    for row in rows:
        if row.get("started") and str(row.get("note") or "").startswith("手动停止"):
            return row
    return None


def env_of(record: dict) -> dict:
    problem = record.get("problem") or {}
    return problem.get("env") or record.get("env") or {}


def reads_of(record: dict) -> list[dict]:
    """What each check read just before the problem (none for a run that went fine)."""
    return list((record.get("problem") or {}).get("reads") or [])


def steps_of(record: dict) -> list[dict]:
    """The steps the run went through before the problem, oldest first."""
    return list((record.get("problem") or {}).get("steps") or [])


def logs_of(record: dict) -> list[dict]:
    problem = record.get("problem") or {}
    return problem.get("logs") or record.get("logs") or []

