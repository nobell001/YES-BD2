"""无人值守: another program starts the tool for one task and waits for its end.

``main.py -t <N> -e`` (ok-script's own flags: run task N, then exit) is how
ok-manager and AUTO-MAS start a tool in their queues (ok-manager issue #162,
Leo 2026-12-31).  ok's own handling did not fit this tool: a run that waits for
the login returns at once and starts again later, so ok closed the game before
anything was done and the queue read it as a success; the exit code was 0
however the run ended; an error or a Stop left the tool open.

So main.py takes the flags off here and ``src/ui/shell/unattended_run.py``
starts the run the way 定时启动 does and watches it to its real end.  The
result is the process exit code and one fixed line in the log and on stdout:

    YES-BD2 RESULT code=0 status=done reason=一键完成日常完成。

Without ``-e`` nothing here is on.  No ok or Qt import: main.py reads this
before they load.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

DONE = 0  # finished; items done earlier today count as finished
FAILED = 1  # something failed, broke off, was stopped, or never started
NEEDS_PERSON = 2  # only somebody at the PC can go on; the game stays open
ALREADY_OPEN = 3  # another copy is open here: nothing was started

STATUS = {
    DONE: "done",
    FAILED: "failed",
    NEEDS_PERSON: "needs_person",
    ALREADY_OPEN: "already_open",
}
PREFIX = "YES-BD2 RESULT"
CLOSED_EARLY = "工具没跑完就关掉了。"
START_FAILED = "工具没能打开，原因在 logs/startup-error.log。"
NOT_ADMIN = "要用管理员身份启动，没有开始跑。"
OPEN_ALREADY = "YES-BD2 已经开着，这次没有跑。"

# The task number (1-based, as ok-script counts); 0 = not an unattended start.
task_number = 0
# What a run said it needs a person for ("" = nothing).
person_needed = ""
_result: int | None = None


def active() -> bool:
    return task_number > 0


def take_flags(argv: list[str]) -> bool:
    """main.py: take ``-t N -e`` (and ``--headless``, which this tool cannot
    do) off ``argv``; True when both are there."""
    global task_number
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("-t", "--task", default="0")
    parser.add_argument("-e", "--exit", action="store_true")
    parser.add_argument("-h", "--headless", action="store_true")
    try:
        known, rest = parser.parse_known_args(argv[1:])
        number = int(known.task)
    except (SystemExit, ValueError):
        return False  # ok-script reads them itself and says what is wrong
    if number <= 0 or not known.exit:
        return False
    argv[1:] = rest
    task_number = number
    return True


def need_person(message: str) -> None:
    """The run waits for the player; with nobody there it ends (the first
    reason stays)."""
    global person_needed
    if active() and not person_needed:
        person_needed = str(message or "").strip() or "需要人工操作。"


def result() -> int | None:
    return _result


def line(code: int, reason: str) -> str:
    return f"{PREFIX} code={code} status={STATUS[code]} reason={' '.join(str(reason).split())}"


def _print(text: str) -> None:
    try:
        print(text, flush=True)  # sys.stdout is None under pythonw
    except (OSError, ValueError, UnicodeError):
        pass


def report(code: int, reason: str, log: Callable[[str], object] | None = None) -> int:
    """Set the result once; the first one stays.  Returns the exit code."""
    global _result
    if _result is None:
        _result = code
        (log or _print)(line(code, reason))
    return _result


def exit_code(code):
    """The code the process ends with: the result, and never 0 without one."""
    if not active():
        return code
    return report(FAILED, CLOSED_EARLY)


def _reset() -> None:
    """Tests only."""
    global task_number, person_needed, _result
    task_number, person_needed, _result = 0, "", None
