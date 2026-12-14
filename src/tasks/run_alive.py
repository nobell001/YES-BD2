"""一键日常 runs the tool did not live to finish (player 2026-12-14
「跑到11项左右的进度的时候自行退出，也没报错」).

run_report saves a run only when it ends: normally, by Stop or by an error
the batch caught.  When the tool itself disappears mid-run (a native crash
that Python cannot catch, such as the OCR's; the PC switched off; another
program ending it) nothing was saved: no 结算, no 问题摘要, no notification,
and the next start said nothing either.

So while a batch runs, its live report is also written to MARK_FILE: when it
begins and when each item starts and ends.  The batch's normal end removes
it, and so does closing the tool (aboutToQuit).  The next start that finds
it, written by a process that is gone, ends that report as 「工具意外关闭」,
saves it like any ended run (the 结算 page and 上次运行 show it), and keeps
a 问题摘要 record with the crash log faulthandler wrote (logs/crash-*.log,
main.py) and the run's last log lines, so the player sees where it broke
off and can send it.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path

from ok import Logger

from src.compat.safe_json import write_text_atomic

logger = Logger.get_logger(__name__)

MARK_FILE = ("configs", "run_in_progress.json")
LOGS = "logs"
LOG_NAME = "ok-bd2.log"
CRASH_GLOB = "crash-*.log"
# The end of a long log is enough: where the run broke off.
LOG_TAIL_BYTES = 8 * 1024 * 1024
LOG_KEEP_LINES = 400
CRASH_KEEP_CHARS = 64 * 1024
# Lines shown on the 问题摘要 itself (the whole log goes in its file).
PROBLEM_LOG_LINES = 12

CRASH_ROW_NOTE = "工具意外关闭"
CRASH_STAGE = "工具意外关闭（没有正常结束）"


def crash_notice(name: str, between: bool = False) -> str:
    where = f"跑完「{name}」后" if between else f"跑到「{name}」时"
    return (
        f"上次{where}工具意外关闭了，没有正常结束"
        "（可能是程序当掉、电脑关机或被别的软件关掉）。已记进问题回报，可以发给作者看。"
    )


_mark_override: str | None = None


def set_mark_file(path: str | None) -> None:
    """Keep the mark somewhere else (tests); None restores the default."""
    global _mark_override
    _mark_override = path


def mark_path() -> Path:
    if _mark_override:
        return Path(_mark_override)
    from src.utils import test_run

    if test_run.active():
        return test_run.scratch().joinpath(*MARK_FILE)
    from ok.util.file import get_relative_path

    return Path(get_relative_path(*MARK_FILE))


def _process_started(pid: int) -> float | None:
    try:
        import psutil

        return float(psutil.Process(pid).create_time())
    except Exception:
        return None


def _alive(pid: int, started: float | None) -> bool:
    """The process that wrote the mark is still running (the same one, not a
    new process that got its number)."""
    now_started = _process_started(pid)
    if now_started is None:
        return False
    return started is None or abs(now_started - float(started)) < 1.0


# ------------------------------------------------------------------ while it runs


def write(report: dict, report_path: str) -> None:
    """The running batch's report, as it is now.  Never breaks a run."""
    try:
        path = mark_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "pid": os.getpid(),
            "pid_started": _process_started(os.getpid()),
            "report_path": str(report_path),
            "seen": time.time(),
            "report": report,
        }
        write_text_atomic(path, json.dumps(data, ensure_ascii=False))
    except Exception as exc:
        logger.debug(f"run mark not written: {exc!r}")


def _remove() -> None:
    try:
        mark_path().unlink(missing_ok=True)
    except Exception as exc:
        logger.debug(f"run mark not removed: {exc!r}")


def clear() -> None:
    """The run ended: its mark goes (never another copy's, the 桌面分身's)."""
    data = _read()
    if data is not None and data.get("pid") not in (None, os.getpid()):
        return
    _remove()


def _read() -> dict | None:
    try:
        data = json.loads(mark_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def note_quit() -> None:
    """The tool is being closed on purpose (window X, tray 退出, a language
    restart): a run it cuts short is not 「意外关闭」."""
    data = _read()
    if data is None or data.get("pid") != os.getpid():
        return
    _remove()


# ------------------------------------------------------------------ next start


def recover(
    now: float | None = None,
    logs: Path | None = None,
    own_started: float | None = None,
    alive=_alive,
) -> dict | None:
    """End the run a gone process left unfinished; its report, or None."""
    data = _read()
    if data is None:
        return None
    try:
        pid = int(data.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    if pid == os.getpid():
        return None  # this copy's own run
    if pid and alive(pid, data.get("pid_started")):
        return None  # still running (the copy in the 桌面分身, say)
    _remove()
    report = data.get("report")
    if not isinstance(report, dict) or not report.get("rows"):
        return None
    now = time.time() if now is None else float(now)
    try:
        seen = float(data.get("seen") or now)
    except (TypeError, ValueError):
        seen = now
    report = _ended(copy.deepcopy(report), seen)
    report_path = str(data.get("report_path") or "")
    _save_report(report, report_path)
    logs = Path(LOGS) if logs is None else Path(logs)
    if own_started is None:
        own_started = _process_started(os.getpid()) or now
    try:
        _save_problem(report, logs, float(report.get("started") or 0.0), float(own_started))
    except Exception as exc:
        logger.error(f"crashed run problem report failed: {exc}")
    logger.warning(f"{report.get('label')}: {report.get('notice')}")
    return report


def _ended(report: dict, seen: float) -> dict:
    from src.tasks import run_report

    name = ""
    for row in report.get("rows") or []:
        if row.get("state") == run_report.RUN:
            row["state"] = run_report.FAIL
            row["note"] = "，".join(part for part in (row.get("note"), CRASH_ROW_NOTE) if part)
            if row.get("started"):
                row["finished"] = seen
                row["duration"] = max(0.0, seen - float(row["started"]))
            name = name or str(row.get("name") or row.get("key") or "")
    between = not name
    if between:
        # Between two items: the last one that ran.
        ran = [row for row in report.get("rows") or [] if row.get("started")]
        name = str((ran[-1].get("name") or ran[-1].get("key")) if ran else "")
    report["finished"] = seen
    report["ended"] = run_report.ENDED_ERROR
    report["current"] = None
    report["crashed"] = True
    report["notice"] = crash_notice(name, between) if name else crash_notice("开始")
    report["crashed_item"] = name
    return report


def _save_report(report: dict, report_path: str) -> None:
    """Into the saved reports, unless a later run of that batch is already there."""
    from ok.util.file import read_json_file, write_json_file

    from src.tasks import run_report

    path = report_path or run_report._report_path()
    try:
        saved = read_json_file(path)
    except Exception:
        saved = None
    if not isinstance(saved, dict):
        saved = {}
    label = str(report.get("label") or "")
    there = saved.get(label)
    if isinstance(there, dict) and float(there.get("started") or 0) > float(
        report.get("started") or 0
    ):
        return
    saved[label] = report
    try:
        write_json_file(path, saved)
    except Exception as exc:
        logger.error(f"save crashed run report failed: {exc}")


# ------------------------------------------------------------------ evidence


_LINE_TIME = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),(\d{3}) (\w+) ")
_LEVELS = {"WARNING": logging.WARNING, "ERROR": logging.ERROR, "CRITICAL": logging.CRITICAL}


def _line_time(line: str) -> tuple[float, int] | None:
    found = _LINE_TIME.match(line)
    if not found:
        return None
    try:
        moment = datetime.strptime(found.group(1), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    level = _LEVELS.get(found.group(3), logging.INFO)
    return moment.timestamp() + int(found.group(2)) / 1000, level


def _tail(path: Path) -> str:
    try:
        size = path.stat().st_size
        with open(path, "rb") as file:
            if size > LOG_TAIL_BYTES:
                file.seek(size - LOG_TAIL_BYTES)
            return file.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def run_lines(logs: Path, since: float, until: float) -> list[tuple[float, int, str]]:
    """The tool log's lines from ``since`` up to ``until`` (this start), oldest
    first; a line without a time (a traceback) goes with the one before it."""
    files = []
    for path in logs.glob(f"{LOG_NAME}*"):
        try:
            if path.stat().st_mtime >= since - 1:
                files.append(path)
        except OSError:
            continue
    # ok-bd2.log.2026-12-13 before ok-bd2.log (midnight rotation).
    files.sort(key=lambda p: (p.name == LOG_NAME, p.name))
    found: list[tuple[float, int, str]] = []
    for path in files:
        at, level = None, logging.INFO
        for line in _tail(path).splitlines():
            stamp = _line_time(line)
            if stamp is not None:
                at, level = stamp
                text = line[_LINE_TIME.match(line).end():]
            else:
                text = line
            if at is None or not (since - 1 <= at < until):
                continue
            found.append((at, level, text))
    return found[-LOG_KEEP_LINES:]


def crash_log(logs: Path, since: float, until: float) -> tuple[str, str]:
    """(file name, text) of the newest crash log written during the run, or ("", "")."""
    best = None
    for path in logs.glob(CRASH_GLOB):
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size <= 0 or not (since - 1 <= stat.st_mtime <= until + 1):
            continue
        if best is None or stat.st_mtime > best[0]:
            best = (stat.st_mtime, path)
    if best is None:
        return "", ""
    try:
        text = best[1].read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "", ""
    return best[1].name, text[-CRASH_KEEP_CHARS:]


def _save_problem(report: dict, logs: Path, since: float, until: float) -> str | None:
    from src.tasks import problem_report

    lines = run_lines(logs, since, until)
    crash_name, crash_text = crash_log(logs, since, until)
    name = str(report.get("crashed_item") or "")
    if crash_name:
        note = f"{report['notice']} 程序当掉时写了 {crash_name}（附在完整记录最前面）。"
    else:
        note = f"{report['notice']} 没有当掉记录（crash log），可能是电脑关机或被别的软件关掉。"
    problem = {
        "at": report["finished"],
        "how": "error",
        "task": name,
        "stage": CRASH_STAGE,
        "note": problem_report.plain(problem_report.scrub(note))[: problem_report.NOTE_CHARS],
        "logs": [
            {"at": at, "level": level, "text": problem_report.scrub(text)[: problem_report.NOTE_CHARS],
             "count": 1}
            for at, level, text in lines[-PROBLEM_LOG_LINES:]
        ],
    }
    if crash_name:
        problem["crash_log"] = crash_name
    rows = report.get("rows") or []
    record = {
        "label": report.get("label"),
        "started": report.get("started"),
        "finished": report["finished"],
        "ended": problem_report.ERROR,
        "crashed": True,
        "problem": problem,
        "counts": {
            state: sum(1 for row in rows if row.get("state") == state)
            for state in ("done", "skip", "fail")
        },
    }
    parts = []
    if crash_text:
        parts.append(f"===== {crash_name} =====\n{problem_report.scrub(crash_text).rstrip()}")
    if lines:
        parts.append(f"===== {LOG_NAME} =====\n" + problem_report.full_log_text(lines))
    return problem_report.save_outside_record(record, "\n\n".join(parts))
