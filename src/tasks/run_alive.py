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

A task run on its own (推剧情, 自动钓鱼 ...) has no batch report; it gets a
mark of its own (``begin_single``).  YES-BD2 #172 (v0.5.69, 2026-12-22): the
log of a 推剧情 stops dead 60 s in, the game was gone too when the tool was
opened again 4 minutes later, and neither the player nor the zip said why.
The next start also says when the PC was started again after the run, with
Windows' record of the bad shutdown (event 41: blue screen code, or power
lost / frozen).
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ElementTree
from datetime import datetime, timezone
from pathlib import Path

from ok import Logger

from src.compat.safe_json import write_text_atomic

logger = Logger.get_logger(__name__)

MARK_FILE = ("configs", "run_in_progress.json")
LOGS = "logs"
# ok-script names its file after config_logger's name ("ok-script"), not
# src/config.py's log_file: players' logs are logs/ok-script.log (YES-BD2 #128
# sent one; Leo's 2K worktrees too), so the crash records of 12-14/15 carried
# no run lines.  ok-bd2.log stays as the fallback.
LOG_NAMES = ("ok-script.log", "ok-bd2.log")
LOG_NAME = LOG_NAMES[0]
CRASH_GLOB = "crash-*.log"
# The end of a long log is enough: where the run broke off.
LOG_TAIL_BYTES = 8 * 1024 * 1024
LOG_KEEP_LINES = 400
CRASH_KEEP_CHARS = 64 * 1024
# Lines shown on the 问题摘要 itself (the whole log goes in its file).
PROBLEM_LOG_LINES = 12

# faulthandler on Windows writes every exception with the error bit, also
# ones Windows hands on and something handles (Python's
# faulthandler_exc_handler returns EXCEPTION_CONTINUE_SEARCH): COM's
# RPC_E_CANTCALLOUT_ININPUTSYNCCALL 0x8001010d is caught by COM itself and the
# tool runs on.  Leo's own PC 12-08: crash-20261208-170929.log holds only that
# dump, from the Qt main loop, written the NEXT day by the same running tool;
# 4 of its 6 crash logs since 10-14 are that.  Such a dump is not why the tool
# went away (12-15 two players' notices said 「程序当掉时写了 crash-…log」
# for any non-empty crash log).  0x800401f0 (COM not started on this thread,
# #123 #177) is the same kind.
_FATAL_HEAD = re.compile(r"(?:Windows fatal exception|Fatal Python error): ([^\n]*)")
_HARMLESS_DUMP = re.compile(r"^code 0x800(?:1[0-9a-f]{4}|401f0)$", re.IGNORECASE)
# 「Stack」 since #183: only the crashing thread is written (main.py).
_CURRENT_THREAD = re.compile(r"(?:Current thread 0x[0-9a-fA-F]+|Stack) \(most recent call first\):\n")
_FRAME = re.compile(r'^\s*File "([^"]*)", line (\d+) in (\S+)')
CAUSE_FRAMES = 2

CRASH_ROW_NOTE = "工具意外关闭"
CRASH_STAGE = "工具意外关闭（没有正常结束）"


def crash_notice(name: str, between: bool = False) -> str:
    where = f"跑完「{name}」后" if between else f"跑到「{name}」时"
    return (
        f"上次{where}工具意外关闭了，没有正常结束"
        "（可能是程序当掉、电脑关机或被别的软件关掉）。已记进问题回报，可以发给作者看。"
    )


def _restart_notice(name: str, between: bool = False) -> str:
    where = f"跑完「{name}」后" if between else f"跑到「{name}」时"
    return (
        f"上次{where}断掉了，之后电脑重新开过机（可能是电脑死机、蓝屏、断电，或自己重启、关机）。"
        "已记进问题回报，可以发给作者看。"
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


def begin_single(name: str) -> bool:
    """The mark of a task run on its own; True when it was written.  A batch
    has its own (run_report), which this never replaces."""
    from src.tasks import run_report

    if not name or run_report.active():
        return False
    now = time.time()
    row = {"key": name, "name": name, "state": run_report.RUN, "started": now,
           "finished": None, "duration": None, "note": ""}
    write({"label": name, "mode": "", "single": True, "started": now, "finished": None,
           "ended": None, "current": name, "rows": [row], "images": {}}, "")
    return True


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
    boot = _boot_time()
    if boot is not None:
        # In every log: a zip that stops mid-run tells whether the PC went too.
        logger.info(f"PC running since {datetime.fromtimestamp(boot):%Y-%m-%d %H:%M:%S}")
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
    logs = Path(LOGS) if logs is None else Path(logs)
    if own_started is None:
        own_started = _process_started(os.getpid()) or now
    last = _last_line(logs, float(report.get("started") or seen), float(own_started))
    restarted = _pc_restarted(max(seen, last or 0.0))
    if report.get("single"):
        # Its mark is written once, at the start: the log says how far it got.
        seen = max(seen, last or 0.0)
    report = _ended(copy.deepcopy(report), seen, restarted)
    if not report.get("single"):  # a single run has no 结算
        _save_report(report, str(data.get("report_path") or ""))
    try:
        _save_problem(report, logs, float(report.get("started") or 0.0), float(own_started), pid)
    except Exception as exc:
        logger.error(f"crashed run problem report failed: {exc}")
    logger.warning(f"{report.get('label')}: {report.get('notice')}")
    return report


def _boot_time() -> float | None:
    try:
        import psutil

        return float(psutil.boot_time())
    except Exception:
        return None


def _pc_restarted(last_seen: float) -> bool:
    """The PC was started again after the run was last seen."""
    boot = _boot_time()
    return boot is not None and boot > last_seen


def _last_line(logs: Path, since: float, until: float) -> float | None:
    lines = run_lines(logs, since, until)
    return lines[-1][0] if lines else None


def _ended(report: dict, seen: float, restarted: bool = False) -> dict:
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
    say = _restart_notice if restarted else crash_notice
    report["notice"] = say(name, between) if name else say("开始")
    report["pc_restarted"] = bool(restarted)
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
    for name in LOG_NAMES:
        found = _run_lines(logs, name, since, until)
        if found:
            return found
    return []


def _run_lines(logs: Path, name: str, since: float, until: float) -> list[tuple[float, int, str]]:
    files = []
    for path in logs.glob(f"{name}*"):
        try:
            if path.stat().st_mtime >= since - 1:
                files.append(path)
        except OSError:
            continue
    # ok-script.log.2026-12-13 before ok-script.log (midnight rotation).
    files.sort(key=lambda p: (p.name == name, p.name))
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


def crash_cause(text: str) -> dict | None:
    """What the crash log says made the tool go: the last dump that is a real
    crash (not a handled 0x8001xxxx COM one), with the crashing thread's
    innermost Python lines.  None when every dump is a harmless one."""

    heads = list(_FATAL_HEAD.finditer(text or ""))
    end = len(text or "")
    for head in reversed(heads):
        dump_end, end = end, head.start()
        kind = head.group(1).strip()
        if _HARMLESS_DUMP.match(kind):
            continue
        frames = []
        current = _CURRENT_THREAD.search(text, head.end(), dump_end)
        if current is not None:
            for line in text[current.end():dump_end].splitlines():
                found = _FRAME.match(line)
                if not found:
                    break
                name = re.split(r"[\\/]", found.group(1))[-1]
                frames.append(f"{name}:{found.group(2)} {found.group(3)}")
                if len(frames) >= CAUSE_FRAMES:
                    break
        return {"kind": kind, "frames": frames}
    return None


def _cause_words(cause: dict) -> str:
    kind = cause["kind"]
    if kind.lower() == "access violation":
        kind = "读写了不能用的内存（access violation）"
    where = " ← ".join(cause["frames"]) if cause["frames"] else "不在 Python 代码里"
    return f"当掉原因：{kind}，在 {where}"


# ------------------------------------------------------- Windows' own record
#
# faulthandler's crash log has only the Python lines (12-14/15 players: our
# paintEvent), not which DLL broke.  Windows writes every crash to the
# Application event log (event 1000 「Application Error」: module, offset,
# exception code), readable without admin on any PC; Leo's 2K showed 4 crashes
# 12-10/11 all at Qt6Gui.dll +0x68af0.  Same module and offset on two players'
# PCs = the same bug; ntdll.dll or ucrtbase.dll = the heap was already broken.
WINDOWS_EVENT_QUERY = "*[System[Provider[@Name='Application Error'] and (EventID=1000)]]"
WINDOWS_EVENT_COUNT = 30
WINDOWS_EVENT_SECONDS = 15
_EVENT_FIELDS = (
    "AppName", "AppVersion", "AppTimeStamp", "ModuleName", "ModuleVersion",
    "ModuleTimeStamp", "ExceptionCode", "FaultingOffset", "ProcessId",
    "ProcessCreationTime", "AppPath", "ModulePath",
)
_EVENT_NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"


def _read_windows_events(
    log: str = "Application", query: str = WINDOWS_EVENT_QUERY, count: int = WINDOWS_EVENT_COUNT
) -> str:
    """The newest events of ``query`` as XML (wevtutil, no window)."""
    if sys.platform != "win32":
        return ""
    try:
        done = subprocess.run(
            ["wevtutil", "qe", log, f"/q:{query}", f"/c:{count}", "/rd:true", "/f:xml"],
            capture_output=True,
            timeout=WINDOWS_EVENT_SECONDS,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.info(f"crashed run: Windows event log not read: {exc}")
        return ""
    return done.stdout.decode("utf-8", errors="replace")


# The PC itself went away: at its next start Windows writes Kernel-Power 41,
# with the blue screen's code (0 = no blue screen seen: power lost, reset
# button, frozen).  Readable without admin too.
SHUTDOWN_EVENT_QUERY = (
    "*[System[Provider[@Name='Microsoft-Windows-Kernel-Power'] and (EventID=41)]]"
)
SHUTDOWN_EVENT_COUNT = 5


def bad_shutdown(since: float, until: float, xml_text: str | None = None) -> dict | None:
    """Windows' record that the PC went down without shutting down, written
    at its start after the run (between ``since`` and ``until``)."""
    if xml_text is None:
        xml_text = _read_windows_events("System", SHUTDOWN_EVENT_QUERY, SHUTDOWN_EVENT_COUNT)
    for event in windows_crashes(xml_text):
        at = event.get("at")
        if at is not None and since <= at <= until:
            return event
    return None


def _shutdown_words(event: dict) -> str:
    try:
        code = int(str(event.get("BugcheckCode") or "0"), 0)
    except ValueError:
        code = 0
    if code:
        return f"Windows 记录：电脑蓝屏，代码 0x{code:08x}"
    return "Windows 记录：电脑没有正常关机就断了（断电、死机或按了重启键）"


def _event_time(text: str) -> float | None:
    found = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", text or "")
    if not found:
        return None
    moment = datetime.strptime(found.group(1), "%Y-%m-%dT%H:%M:%S")
    return moment.replace(tzinfo=timezone.utc).timestamp()


def windows_crashes(xml_text: str) -> list[dict]:
    """Application Error events (newest first) as dicts of their fields plus
    ``at`` (epoch).  wevtutil prints one <Event> after another, no root."""
    events = []
    for chunk in re.findall(r"<Event[ >].*?</Event>", xml_text or "", re.DOTALL):
        try:
            root = ElementTree.fromstring(chunk)
        except ElementTree.ParseError:
            continue
        fields: dict = {}
        data = root.findall(f"{_EVENT_NS}EventData/{_EVENT_NS}Data")
        for index, item in enumerate(data):
            name = item.get("Name") or (_EVENT_FIELDS[index] if index < len(_EVENT_FIELDS) else "")
            if name:
                fields[name] = (item.text or "").strip()
        created = root.find(f"{_EVENT_NS}System/{_EVENT_NS}TimeCreated")
        fields["at"] = _event_time(created.get("SystemTime", "")) if created is not None else None
        events.append(fields)
    return events


def _pid_of(event: dict) -> int | None:
    text = str(event.get("ProcessId") or "").strip()
    try:
        return int(text, 16) if text.lower().startswith("0x") else int(text)
    except ValueError:
        return None


def windows_crash(pid: int, since: float, until: float, xml_text: str | None = None) -> dict | None:
    """Windows' record of how the crashed run's process ended: the event whose
    process id is ``pid`` and time is inside the run, else None."""
    if xml_text is None:
        xml_text = _read_windows_events()
    for event in windows_crashes(xml_text):
        at = event.get("at")
        if at is None or not (since - 60 <= at <= until + 60):
            continue
        if pid and _pid_of(event) not in (None, pid):
            continue
        app = str(event.get("AppName") or "").lower()
        if not pid and not app.startswith("python"):
            continue
        return event
    return None


def _short_offset(text: str) -> str:
    try:
        return hex(int(str(text), 16))
    except ValueError:
        return str(text)


def _windows_words(event: dict) -> str:
    module = event.get("ModuleName") or "?"
    version = event.get("ModuleVersion") or ""
    code = str(event.get("ExceptionCode") or "").lower()
    code = code if code.startswith("0x") else f"0x{code}"
    where = f"{module}" + (f" {version}" if version else "")
    offset = _short_offset(event.get("FaultingOffset") or "")
    return f"Windows 记录：当在 {where} +{offset}，错误码 {code}"


def _windows_block(event: dict) -> str:
    lines = [f"{key}: {event[key]}" for key in _EVENT_FIELDS if event.get(key)]
    return "\n".join(lines)


def _save_problem(
    report: dict, logs: Path, since: float, until: float, pid: int = 0,
    windows=windows_crash, shutdown=bad_shutdown,
) -> str | None:
    from src.tasks import problem_report

    lines = run_lines(logs, since, until)
    crash_name, crash_text = crash_log(logs, since, until)
    name = str(report.get("crashed_item") or "")
    cause = crash_cause(crash_text) if crash_name else None
    try:
        native = windows(pid, since, until)
    except Exception as exc:
        logger.info(f"crashed run: Windows event log not read: {exc}")
        native = None
    down = None
    if report.get("pc_restarted"):
        try:
            down = shutdown(float(report["finished"]), until)
        except Exception as exc:
            logger.info(f"crashed run: Windows shutdown record not read: {exc}")
    if cause is not None:
        note = (
            f"{report['notice']} 程序当掉时写了 {crash_name}（附在完整记录最前面）。"
            f"{_cause_words(cause)}。"
        )
    elif native is not None:
        note = f"{report['notice']} 工具是当掉的。"
    elif down is not None:
        note = f"{report['notice']} 工具没有当掉记录，多半是电脑自己断的，不是工具当掉。"
    elif crash_name:
        note = (
            f"{report['notice']} 没有当掉记录：{crash_name} 里只有 Windows 自己处理掉的无害记录，"
            "工具不是当掉的，可能是电脑关机、睡眠或被别的软件关掉。"
        )
    else:
        note = f"{report['notice']} 没有当掉记录（crash log），可能是电脑关机或被别的软件关掉。"
    if native is not None:
        note = f"{note}{_windows_words(native)}。"
    if down is not None:
        note = f"{note}{_shutdown_words(down)}。"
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
    if cause is not None:
        problem["crash_cause"] = _cause_words(cause)
    if native is not None:
        problem["crash_windows"] = _windows_words(native)
    if down is not None:
        problem["pc_down"] = _shutdown_words(down)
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
    if native is not None:
        block = problem_report.scrub(_windows_block(native))
        parts.append(f"===== Windows 当机记录（事件 1000）=====\n{block}")
    if crash_text:
        parts.append(f"===== {crash_name} =====\n{problem_report.scrub(crash_text).rstrip()}")
    if lines:
        parts.append(f"===== {LOG_NAME} =====\n" + problem_report.full_log_text(lines))
    return problem_report.save_outside_record(record, "\n\n".join(parts))
