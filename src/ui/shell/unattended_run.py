"""Runs the one task of an unattended start (src/utils/unattended.py) and ends
the tool with its result.

The run starts like 定时启动's: the tool opens the game, logs in, then runs.
A run may return several times before it is over (waiting for the login, the
game reopened after 闪退 or for the new day); it is over when it returns
without a login still to wait for.
"""

from __future__ import annotations

import os
import threading
import time

from ok import Logger
from ok.task.exceptions import FinishedException, TaskDisabledException
from PySide6.QtCore import QObject, QTimer

from src.ui.shell import data
from src.utils import unattended

logger = Logger.get_logger(__name__)

LOOK_MS = 1000
# Nothing runs, waits or starts for this many looks and no result: it never began.
IDLE_LOOKS = 20
# The toast and the picture of the end, as ok-script waits before it closes the game.
SETTLE_SECONDS = 5.0
# 跑完通知 (WeChat) is sent on its own thread; it gets this long.
NOTIFY_SECONDS = 30.0
# Quitting that did not work (a window refused to close) ends by force after this.
QUIT_SECONDS = 20.0

NO_SUCH_TASK = "没有第 {n} 个任务，没有开始跑。"
REFUSED = "没能开始，原因看这行上面的日志。"
STOPPED = "被手动停止。"
NEVER_BEGAN = "没有跑起来。"


class UnattendedRun(QObject):
    def __init__(self, parent=None, close=None):
        super().__init__(parent)
        self._close = close or close_and_quit
        self.task = None
        # (code, reason, close the game), set on the task's thread.
        self.outcome: tuple[int, str, bool] | None = None
        self.start_error = ""
        self._idle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_MS)
        from src.ui.shell.safe import guarded

        self._timer.timeout.connect(guarded("unattended run", self.look))

    # ---------------------------------------------------------------- start

    def begin(self) -> bool:
        """The tool is open: start the task."""
        from src.ui.shell import actions, clone_flow

        tasks = data.onetime_tasks()
        number = unattended.task_number
        if number > len(tasks):
            self.finish(unattended.FAILED, NO_SUCH_TASK.format(n=number), close_game=False)
            return False
        self.task = tasks[number - 1]
        logger.info(f"unattended: task {number} {getattr(self.task, 'name', '')}")
        self._watch(self.task)
        self._hear_start_errors()
        if not actions.game_running():
            clone_flow.log_in_this_run()  # the tool opens the game, so it logs in too
        run_mode = None
        if hasattr(self.task, "request_run_mode"):
            from src.tasks.DailyBatchTask import RUN_MODE_INCOMPLETE

            # What is done today is not done (and paid for) again when the
            # queue tries once more.
            run_mode = RUN_MODE_INCOMPLETE
        # by_player: an item that just failed runs again at once.  Skipped for
        # its failure wait, a second try ended as 「完成」 with it undone.
        started = actions.start(self.task, None, run_mode, by_player=True, here=True)
        if not started:
            self.finish(unattended.FAILED, REFUSED, close_game=False)
            return False
        self._timer.start()
        return True

    def _watch(self, task) -> None:
        """Note how each ``run()`` of the task ends."""
        run = task.run

        def watched(*args, **kwargs):
            self.outcome = None
            try:
                value = run(*args, **kwargs)
            except TaskDisabledException:
                # Somebody at the PC pressed 停止: their game stays open.
                self.outcome = (unattended.FAILED, STOPPED, False)
                raise
            except FinishedException:
                raise  # the tool is closing
            except Exception as exc:
                self.outcome = (unattended.FAILED, f"程序出错：{exc!r}", True)
                raise
            if not getattr(task, "_start_after_login", False):
                self.outcome = self._judge(value)
            return value

        task.run = watched

    def _judge(self, value) -> tuple[int, str, bool]:
        from src.tasks import run_report
        from src.tasks.BaseBD2Task import task_info_snapshot
        from src.tasks.DailyBatchTask import failure_note

        info = task_info_snapshot(self.task)
        status = str(info.get("状态", "") or "").strip()
        if value or value is None:  # None: a task that says nothing either way
            return unattended.DONE, status or "完成。", True
        if getattr(self.task, "_report_ended", None) == run_report.ENDED_SETUP:
            # Settings only the player can change.
            return unattended.NEEDS_PERSON, status, False
        names = str(info.get("失败", "") or "").strip(" -")
        reason = status or failure_note(self.task)
        return unattended.FAILED, f"{reason}失败：{names}" if names else reason, True

    def _hear_start_errors(self) -> None:
        from ok.core.events import communicate

        communicate.starting_emulator.connect(self._start_step)

    def _start_step(self, done, error, _seconds=0) -> None:
        if done and error:
            self.start_error = str(error)

    # ----------------------------------------------------------------- watch

    def look(self) -> None:
        if unattended.result() is not None:
            self._timer.stop()
            return
        if unattended.person_needed:
            self.finish(unattended.NEEDS_PERSON, unattended.person_needed, close_game=False)
            return
        if self.outcome is not None:
            code, reason, close_game = self.outcome
            self.finish(code, reason, close_game)
            return
        waiting = bool(getattr(self.task, "_start_after_login", False))
        asks = self._login_asks_player() if waiting else ""
        if asks:
            self.finish(unattended.NEEDS_PERSON, asks, close_game=False)
            return
        if waiting or self._going():
            self._idle = 0
            return
        self._idle += 1
        if self._idle >= IDLE_LOOKS:
            self.finish(unattended.FAILED, self._why_never())

    def _going(self) -> bool:
        from src.compat.start_watchdog import start_in_progress

        return (
            bool(getattr(self.task, "enabled", False))
            or data.current_task() is self.task
            or start_in_progress()
        )

    @staticmethod
    def _login():
        from src.ui.shell import actions

        return actions._login_task()

    def _login_asks_player(self) -> str:
        """What the login waits for the player to do, "" when nothing."""
        from src.utils.sign_in_page import SIGN_IN_MESSAGE
        from src.utils.terms_dialog import TERMS_MESSAGE

        login = self._login()
        if login is None:
            return ""
        if login.waiting_on_terms():
            return TERMS_MESSAGE
        return SIGN_IN_MESSAGE if login.waiting_on_sign_in() else ""

    def _why_never(self) -> str:
        """The start's own error, else what the login said last (it cancels a
        run it cannot get into the game)."""
        if self.start_error:
            return self.start_error
        from src.tasks.BaseBD2Task import task_info_snapshot

        login = self._login()
        said = "" if login is None else str(task_info_snapshot(login).get("最后动作", "") or "")
        return f"{NEVER_BEGAN}自动登录：{said}" if said else NEVER_BEGAN

    # ------------------------------------------------------------------- end

    def finish(self, code: int, reason: str, close_game: bool = True) -> None:
        if unattended.result() is not None:
            return
        self._timer.stop()
        unattended.report(code, reason, logger.info)
        self._close(code, close_game)


def close_and_quit(code: int, close_game: bool) -> None:
    threading.Thread(
        target=_close_and_quit, args=(code, close_game), name="UnattendedEnd", daemon=True
    ).start()


def _close_and_quit(code: int, close_game: bool) -> None:
    try:
        time.sleep(SETTLE_SECONDS)
        for thread in threading.enumerate():
            if thread.name == "RunNotify":
                thread.join(NOTIFY_SECONDS)
        if close_game:
            from src.utils import game_process

            if not game_process.close_game():
                logger.warning("unattended: the game did not close, left open")
        from ok.core.events import communicate

        communicate.quit.emit()
        time.sleep(QUIT_SECONDS)
        logger.warning("unattended: the tool did not quit, ending it")
    except Exception as exc:
        logger.error("unattended: closing failed", exc)
    os._exit(code)


def _exit_watchdog_with_result() -> None:
    """ok-script ends a tool that hangs while closing itself after 3 s, with
    the Qt loop's 0; it ends with the result."""
    from ok.util import process

    original = process.start_exit_watchdog

    def start_exit_watchdog(grace_period=3.0, exit_code=0, force_exit=None):
        return original(grace_period, unattended.exit_code(exit_code), force_exit)

    process.start_exit_watchdog = start_exit_watchdog


def begin(shell) -> UnattendedRun:
    _exit_watchdog_with_result()
    run = UnattendedRun(shell)
    run.begin()
    return run
