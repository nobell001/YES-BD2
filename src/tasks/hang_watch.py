"""A run stuck inside one OCR call is told, not left silent (Leo 2026-12-12 優化 3).

The 10-second stuck watch (frozen_screen.FrozenWatch) looks at every captured
picture, so it only works while the run keeps capturing.  A run stuck inside
one OCR call (OpenVINO; the test suite has seen it sit idle there) captures
nothing more: before, 一键日常 just stood there with no error, no 问题摘要 and
no word to the player.

Every OCR read the tool makes goes through ``BaseBD2Task.ocr`` inside
``ocr_call()``, which marks the thread as inside the OCR.  A small watcher
thread looks every LOOK_SECONDS: the same OCR call still not returned after
HANG_SECONDS is a stuck OCR: the log gets where it stuck (with the stack), the
问题摘要 keeps it, and the player gets one notification saying what to do.
A Python thread cannot be pulled out of a native call, so the run goes on by
itself if the call ever returns; the player is told to press 停止, or restart
the tool if that does not work.  Only an OCR call counts: a long sleep, a
pause (F9) or the player's mouse wait never do.

The watcher never takes other threads' frames (YES-BD2 #131-#135, 2026-12-16):
it used to look with ``sys._current_frames()``, which also froze the UI
thread's paintEvent frame and kept its QPainter alive past the paint; the
tool then crashed in Qt (see src/utils/thread_stacks.py).  The stack in the
report comes from ``thread_stacks.stacks()`` (faulthandler, no frame objects).
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

from ok.util.logger import Logger

from src.utils import thread_stacks

logger = Logger.get_logger(__name__)

# One OCR read takes well under a second (a whole 4K frame ~0.3 s); one
# call this long is no slow PC.
HANG_SECONDS = 120.0
LOOK_SECONDS = 10.0
STACK_LINES = 12


@dataclass
class _Entry:
    task: object
    thread_id: int
    key: tuple | None = None
    since: float = 0.0
    reported: bool = False


_lock = threading.Lock()
# Every OCR read the tool starts (BaseBD2Task.ocr): a run reading again and
# again is moving, even when each look lands on the same line.
_ocr_reads = 0
_ocr_seconds = 0.0
_entries: dict[int, _Entry] = {}
# thread id -> number of the OCR read that thread is inside right now.
_open_reads: dict[int, int] = {}
_thread: threading.Thread | None = None


def start(task) -> None:
    """Watch the calling thread while it runs ``task``."""
    global _thread
    entry = _Entry(task, threading.get_ident())
    with _lock:
        _entries[entry.thread_id] = entry
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="bd2-hang-watch", daemon=True)
            _thread.start()


def stop(task) -> None:
    with _lock:
        for thread_id, entry in list(_entries.items()):
            if entry.task is task:
                del _entries[thread_id]


@contextmanager
def ocr_call():
    """Around one OCR read: counts it and marks this thread as inside it."""
    global _ocr_reads, _ocr_seconds
    thread_id = threading.get_ident()
    started = time.monotonic()
    with _lock:
        _ocr_reads += 1
        _open_reads[thread_id] = _ocr_reads
    try:
        yield
    finally:
        with _lock:
            _open_reads.pop(thread_id, None)
            _ocr_seconds += time.monotonic() - started


def ocr_seconds() -> float:
    """How long those reads took in all."""
    return _ocr_seconds


def ocr_reads() -> int:
    """OCR reads the tool started so far (per 一键日常 item in its log line)."""
    return _ocr_reads


def _loop() -> None:
    while True:
        time.sleep(LOOK_SECONDS)  # 自己等：看守线程每 10 秒看一次，不是等画面
        with _lock:
            if not _entries:
                continue
        try:
            look()
        except Exception as exc:  # the watcher must never take anything down
            logger.warning(f"hang watch look failed: {exc!r}")


def _paused(task) -> bool:
    for owner in (task, getattr(task, "executor", None)):
        try:
            if bool(getattr(owner, "paused", False)):
                return True
        except Exception:
            pass
    return False


def look(now: float | None = None) -> list[str]:
    """Report each watched run stuck in the OCR; returns what was reported."""
    now = time.monotonic() if now is None else now
    with _lock:
        entries = list(_entries.values())
        open_reads = dict(_open_reads)
    reported = []
    for entry in entries:
        key = open_reads.get(entry.thread_id)
        if key is not None and _paused(entry.task):
            key = None
        if key is None or key != entry.key:
            entry.key, entry.since, entry.reported = key, now, False
            continue
        if entry.reported or now - entry.since < HANG_SECONDS:
            continue
        entry.reported = True
        reported.append(_report(entry, now - entry.since))
    return reported


def _report(entry: _Entry, seconds: float) -> str:
    task = entry.task
    name = str(getattr(task, "name", "") or "")
    try:
        lines = thread_stacks.stacks().get(entry.thread_id, [])
        stack = "\n".join(lines[-STACK_LINES:])
    except Exception as exc:
        stack = f"(stack unreadable: {exc!r})"
    logger.warning(f"{name}: stuck {seconds:.0f}s inside OCR, stack:\n{stack}")
    text = (
        f"{name}：读字（OCR）卡住 {seconds:.0f} 秒没有返回，画面不会再往下走。"
        "已记进日志和问题摘要。请按「停止」再重新开始；按停止也停不下来的话，请关掉工具重开。"
    )
    try:
        from src.tasks import problem_report

        problem_report.note_problem(task, "error", text)
    except Exception as exc:
        logger.warning(f"hang watch problem note failed: {exc!r}")
    try:
        task.log_warning(text, notify=True)
    except Exception:
        logger.warning(text)
    return text
