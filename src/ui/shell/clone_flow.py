"""桌面分身 from the buttons: one press runs a task on the clone desktop.

Leo (2026-10-03, 10:28) found it too many steps to open the tool, then the
tool in the clone, then the game, then leave fullscreen; at 10:37 he asked
for no mode switch, just a separate start button on 首页 that reminds first
and then goes in (前往).  前往 opens the clone, starts the tool there and
hands it that one task; the tool in the clone opens the game itself and runs
it.  The tool outside stays open to show progress, reports and settings
(13:04), but does not start tasks while the clone's tool runs.

The start button is the only trigger: the job is a one-shot file that the
tool in the clone reads, and deletes before starting, only within ten minutes
of the press.  A tool opened any other way never starts anything by itself (Leo
removed every auto-run on opening, 2026-10-03).
"""

from __future__ import annotations

import functools
import json
import threading
import time

from ok import Logger
from PySide6.QtCore import QObject, QTimer

from src.ui.shell import ask_box, data
from src.ui.shell.safe import guarded
from src.ui.shell.widgets import t, tf
from src.utils import clone_desktop, clone_frozen_game, login_waiters, player_call, relogin_guard

logger = Logger.get_logger(__name__)

# Ten minutes to type the password; a job older than that is dropped.
WAIT_SECONDS = 600
# After the viewer started the tool in the clone, how long until that tool
# shows itself (its status file, or the job taken) before the player is told.
# A cold start of ok-script and OCR in a fresh session takes well under a
# minute; YES-BD2 #110 waited silently under 「工具正在桌面分身里跑」 while
# nothing ran there.  Only a notice: the job still waits WAIT_SECONDS for a
# slow tool (review 2026-12-05: cancelling at 120 s lost late starts).
TOOL_OPEN_SECONDS = 120
# The tool in the clone writes its status every second (_publish).
STATUS_FRESH_SECONDS = 10


class _Launch(QObject):
    def __init__(self):
        super().__init__()
        self.started_at = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(guarded("clone launch check", self._poll, self.timer.stop))
        self.window = None
        self.scheduled = False
        # Set once the viewer reported 「started」: now waiting for the tool there.
        self.started_wall = 0.0
        self.tool_since: float | None = None
        self.had_job = False
        self.told_slow = False

    def start(self, window, scheduled: bool = False) -> None:
        self.window = window
        self.scheduled = scheduled
        self.started_at = time.monotonic()
        # Wall clock, as the status file's 「at」: only a status written after
        # this start is the new tool (an earlier clone's tool may have left one).
        self.started_wall = time.time()
        self.tool_since = None
        self.told_slow = False
        self.timer.start(1000)

    def active(self) -> bool:
        return self.timer.isActive()

    def _poll(self) -> None:
        if self.tool_since is not None:
            self._wait_for_tool()
            return
        result = clone_desktop.launch_result()
        waited = time.monotonic() - self.started_at
        if result is None:
            if waited > WAIT_SECONDS or (waited > 30 and not clone_desktop.viewer_running()):
                self.timer.stop()
                clone_desktop.clear_job()
                self._scheduled_failed("桌面分身没有打开")
            return
        if result.startswith(("started", "running")):
            # Leo (2026-10-03, 13:04): this tool stays open to show progress,
            # reports and settings while the one in the clone runs.
            message(self.window, "工具已经在分身里开始跑，这里可以看进度和报告")
            # Started is not running: make sure the tool there really came up.
            self.tool_since = time.monotonic()
            self.had_job = clone_desktop.job_waiting(WAIT_SECONDS)
            return
        self.timer.stop()
        clone_desktop.clear_job()
        message(self.window, launch_failure_text(result), error=True)
        self._scheduled_failed(launch_failure_text(result))

    def _tool_alive(self) -> bool:
        if clone_desktop.read_status(STATUS_FRESH_SECONDS, since=self.started_wall) is not None:
            return True
        # Taken: the job file is gone (its age does not matter here, an
        # expired job is not a taken one).
        return self.had_job and not clone_desktop.job_waiting(float("inf"))

    def _wait_for_tool(self) -> None:
        if self._tool_alive():
            self.timer.stop()
            logger.info("clone: the tool in the clone is up")
            return
        if not clone_desktop.viewer_running():
            # Closed by the player before the tool came up: nothing to tell.
            self.timer.stop()
            return
        now = time.monotonic()
        if not self.told_slow and now - (self.tool_since or now) > TOOL_OPEN_SECONDS:
            # A notice only: the job keeps waiting for a slow tool.
            self.told_slow = True
            logger.warning(f"clone: the tool in the clone is not up after {TOOL_OPEN_SECONDS} s, still waiting")
            message(self.window, tool_slow_text())
        if now - self.started_at <= WAIT_SECONDS:
            return
        # The job's own limit (take_job drops it after WAIT_SECONDS): now it is over.
        self.timer.stop()
        logger.warning(f"clone: the tool in the clone never came up, job dropped after {WAIT_SECONDS} s")
        clone_desktop.clear_job()
        why = tool_not_up_text()
        message(self.window, why, error=True)
        self._scheduled_failed(why)

    def _scheduled_failed(self, why: str) -> None:
        """定时启动 sent it: the 跑完通知 says why nothing ran, now."""
        if not self.scheduled:
            return
        self.scheduled = False
        from src.ui.shell import schedule_ui

        schedule_ui.clone_failed(why)


def tool_slow_text() -> str:
    """The tool in the clone is slow to come up: the job still waits for it."""
    return tf(
        "分身里的工具 {seconds} 秒还没打开，会继续等它。一直没打开的话，请在分身里自己打开 YES-BD2；还是不行请把 {folder} 里的 viewer.log 传给我们",
        seconds=str(TOOL_OPEN_SECONDS),
        folder=str(clone_desktop.DATA_DIR),
    )


def tool_not_up_text() -> str:
    """The tool in the clone never came up while the job could wait."""
    return tf(
        "分身里的工具一直没有打开，这次没有开始跑。请在分身里自己打开 YES-BD2 再按一次开始；还是不行请把 {folder} 里的 viewer.log 传给我们",
        folder=str(clone_desktop.DATA_DIR),
    )


def launch_failure_text(result: str) -> str:
    """What the player sees when the viewer reports ``failed ...``."""
    kind, code = clone_desktop.launch_failure(result)
    if kind == "nolistener":
        # Tried off and on already (CloneDesktop.cs WakeListener).
        return tf(
            "连不上桌面分身（Windows 代码 {code}）：这台电脑的 Windows 没有启动分身要用的功能，不是密码的问题。请依序试：重新开机再试 → 在「开始」按钮上点右键选「终端（管理员）」，输入 sfc /scannow 按 Enter，跑完重新开机再试 → 还不行就是这个 Windows 少了这个功能（常见于精简版），请用「这台桌面」跑",
            code=str(code),
        )
    if kind == "noconnect":
        # Windows' own text for 516 talks about remote access and a PC that is
        # off, which told the player nothing (B站 report 2026-10-14).
        return tf(
            "连不上桌面分身（Windows 代码 {code}），不是密码的问题。请依序试：重开工具再按一次 → 重新开机再试 → 还不行请把 {folder} 里的 viewer.log 传给我们",
            code=str(code),
            folder=str(clone_desktop.DATA_DIR),
        )
    reason = result.partition(" ")[2]
    # The viewer's words; "the tool did not open" sent players looking in
    # the wrong place when the sign-in itself failed (Leo 2026-10-14).
    if reason == "沒有登入分身":
        return t("没能登录桌面分身，请看「使用说明」的「桌面分身」里的「登录失败」")
    if reason == "沒有輸入密碼":
        return t("没有输入密码，桌面分身没有打开")
    return tf("分身里没能自动打开工具（{reason}），请在分身里自己打开", reason=reason)


_launch: _Launch | None = None


def launching() -> bool:
    return _launch is not None and _launch.active()


def available() -> bool:
    """首页 shows 「在桌面分身跑」 only outside the clone on Windows Pro and up."""
    return clone_desktop.supported() and not clone_desktop.in_clone()


def ready_to_go() -> bool:
    """Set up and signed-in ready: 前往 would go straight into the clone."""
    return (
        not clone_desktop.viewer_removed()
        and clone_desktop.ready()
        and clone_desktop.remote_desktop_service() not in ("disabled", "missing")
        and not clone_desktop.hello_only()
    )


def ask_and_start(
    window,
    task,
    run_mode: str | None = None,
    stages: list[int] | None = None,
    items: list[str] | None = None,
) -> bool:
    """Leo (2026-10-03, 10:37): remind first, then 前往 goes into the clone.
    ``stages``: 塔洛斯's ticked stages, ``items``: the only items 一键日常 does;
    kept when a fix here opens the clone."""
    if task is None or data.busy():
        return False
    # Leo (2026-10-03 14:35): short bullet points.
    intro = "• 纯后台执行：游戏在独立的分身窗口里跑，缩小也照跑\n• 照常用电脑，鼠标键盘不会被抢"
    hello = clone_desktop.hello_only()
    service = clone_desktop.remote_desktop_service()
    if clone_desktop.viewer_removed():
        steps = tf(
            "分身程序不见了，可能被防毒软件（例如 360、火绒）删掉了：\n"
            "• 在防毒软件把这个文件夹设为信任：{folder}\n"
            "• 再按「第一次设置」重新建立",
            folder=str(clone_desktop.DATA_DIR),
        )
        yes = "第一次设置"
    elif not clone_desktop.ready():
        steps = t((
            "第一次要先设置：\n"
            "• 会跳出 Windows 确认，请按「是」\n"
            "• 设置好后再按一次这个按钮"
        ))
        yes = "第一次设置"
    elif service == "missing":
        # Nothing to fix from here: the service itself is gone (B站 2026-10-14).
        steps = t((
            "这台电脑不能用桌面分身：\n"
            "• 分身要靠 Windows 的「远程桌面服务」，这台电脑没有这个服务\n"
            "• 常见于精简版 Windows，或用过系统优化／精简工具\n"
            "• 请改用一般模式"
        ))
        yes = "知道了"
    elif service == "disabled":
        steps = t((
            "要先打开一个 Windows 服务：\n"
            "• 分身要靠「远程桌面服务」开第二个桌面，这台电脑把它停用了\n"
            "• 按「帮我打开」，Windows 确认请按「是」\n"
            "• 只是让服务能启动，别的电脑还是连不进来"
        ))
        yes = "帮我打开"
    elif hello:
        # Players could not find the Settings switch: Windows hides it when
        # face, fingerprint and PIN are all unavailable (2026-10-12).  Leo
        # chose a button that turns it off for them.
        steps = t((
            "要先关掉一个 Windows 设置：\n"
            "• 分身要用帐户密码登录，这台电脑现在只允许 Windows Hello\n"
            "• 按「帮我关掉」，Windows 确认请按「是」\n"
            "• 第一次进分身要打帐户密码（不是 PIN），之后会记住"
        ))
        yes = "帮我关掉"
    else:
        steps = t((
            "按「前往」后：\n"
            "• Windows 确认请按「是」\n"
            "• 第一次要打账户密码（不是 PIN），之后会记住\n"
            "• 游戏和日常自动开始，进度在这里看"
        ))
        yes = "前往"
    # Translated in parts: the catalogs hold each part, not the joined text.
    text = t(intro) + "\n\n" + steps
    no = "" if yes == "知道了" else "取消"
    if not ask_box.ask(window, "在桌面分身跑", text, yes, no, icon_name="monitor"):
        return False
    if not clone_desktop.ready():
        clone_desktop.run_setup()
        return False
    if service == "missing":
        return False
    if service == "disabled":
        if not clone_desktop.enable_remote_desktop_service():
            message(window, "「远程桌面服务」没有打开（Windows 的确认按了「否」或改不了）", error=True)
            return False
        if hello:
            # One fix per press: the next press shows the Hello note.
            message(window, "「远程桌面服务」已经打开，请再按一次「开始」")
            return False
    if hello and not clone_desktop.turn_off_hello_only():
        return False
    return open_clone(window, task, run_mode, stages=stages, items=items)


# A handed-over task is taken a moment before the clone says it runs: 开始
# could be pressed again in between (live 2K 2026-12-22).
JOB_GAP_SECONDS = 5.0
_job_seen: dict = {"at": None}


def busy_in_clone() -> bool:
    """Outside the clone: a run is going, or about to start, in the clone.

    Only a run blocks a start here: the tool left open in the clone after its
    run stopped does not (Leo 2026-10-07, 继续 was refused after he stopped
    the run in the clone); ``end_idle_clone`` closes that clone instead.
    """
    if clone_desktop.in_clone():
        return False
    if launching() or remote_task() is not None:
        _job_seen["at"] = None
        return True
    if clone_desktop.job_waiting(WAIT_SECONDS):
        _job_seen["at"] = time.monotonic()
        return True
    seen = _job_seen["at"]
    return seen is not None and time.monotonic() - seen < JOB_GAP_SECONDS


# Why an automatic start (打开就自动跑 / 定时启动) cannot go to the 桌面分身
# by itself; it then runs on the desktop as before (the run is the goal).
AUTO_NOT_SET_UP = "桌面分身还没设置好"
AUTO_NO_SAVED_SIGN_IN = "桌面分身没有记住登录，没人在电脑前打不了密码"
AUTO_NOT_ADMIN = "工具没有以管理员身份打开，打开分身要按 Windows 确认"
AUTO_GAME_ON_DESKTOP = "游戏已经在桌面开着"


def auto_problem(scheduled: bool) -> str | None:
    """None when an automatic start can open the 桌面分身 with nobody at the
    PC; else why not, in player words.

    定时启动 often comes with nobody there: a Windows sign-in box or a
    Windows confirmation would wait for ever, so those must not be needed.
    """
    if not available() or not ready_to_go():
        return AUTO_NOT_SET_UP
    if scheduled and not clone_desktop.saved_sign_in():
        return AUTO_NO_SAVED_SIGN_IN
    if scheduled and not clone_desktop.is_admin():
        return AUTO_NOT_ADMIN
    if game_on_desktop():
        return AUTO_GAME_ON_DESKTOP
    return None


def game_on_desktop() -> bool:
    """The game is open on this desktop and the 桌面分身 would open a second
    one: one account in two games, each login throws the other out (YES-BD2
    PR #126, 954708775).  False when Windows would not say, and when the tool
    is already up in the clone (the run is only handed over)."""
    if clone_desktop.in_clone() or clone_desktop.tool_running_in_clone():
        return False
    from src.utils import game_process

    return game_process.game_running() is True


def _open_beside_desktop_game(window) -> bool:
    """A press with the game open on the desktop: say what happens first."""
    return ask_box.ask(
        window,
        "桌面上的游戏还开着",
        "同一个账号不能同时开两个游戏：分身里的游戏登录后，桌面这个会断线，两边还可能一直互相挤下线。\n"
        "建议先关掉桌面的游戏，再开桌面分身。",
        "还是要开",
        "先不开",
        icon_name="monitor",
    )


def auto_start(window, task, run_mode: str | None, scheduled: dict | None = None) -> bool:
    """打开就自动跑 / 定时启动 chose 在桌面分身跑: open it (or hand the run to
    the tool already open there).  ``scheduled``: the slot's own items and
    settings, for the tool in the clone (another process)."""
    auto = {"scheduled": scheduled}
    logger.info(
        f"clone: automatic start of {getattr(task, 'name', task)} in the 桌面分身"
        f"{' (定时启动)' if scheduled is not None else ''}"
    )
    return open_clone(window, task, run_mode, auto)


def hand_to_clone(
    window,
    task,
    run_mode: str | None = None,
    auto: dict | None = None,
    stages: list[int] | None = None,
    items: list[str] | None = None,
) -> bool:
    """Outside: the tool is open in the clone and free, so it runs ``task``.

    Leo 2026-10-07: 继续 after a run in the clone stopped should go on there,
    with no question; the game is there anyway.  The tool in the clone takes
    the job within five seconds (``_run_pending_job``).
    """
    if clone_desktop.in_clone() or not clone_desktop.tool_running_in_clone():
        return False
    if clone_outdated():
        return False
    _request_job(window, task, run_mode, auto, stages, items)
    logger.info(f"clone: handed {task.name} (mode {run_mode or '-'}) to the tool in the clone")
    if window is not None:
        message(window, "交给桌面分身里的工具跑，进度在这里看")
    return True


def end_idle_clone(window) -> bool:
    """Outside: close a clone that runs nothing before a run here; True to go on.

    The game may still be open in the clone, and a start here would open a
    second one, so the clone is closed first, after asking.
    """
    if clone_desktop.in_clone() or not clone_desktop.clone_open():
        return True
    if window is None:
        return False
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    text = (
        "分身里现在没在跑任务，但分身还开着。\n"
        "要在这里跑，得先关掉分身（分身里的游戏和工具会一起关）。"
    )
    if not ask_box.ask(window, "桌面分身还开着", text, "关掉分身并开始", icon_name="monitor"):
        return False
    if busy_in_clone():
        message(window, "分身里刚开始跑任务，这里先不开始", error=True)
        return False
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        ended = clone_desktop.end_clone()
    finally:
        QApplication.restoreOverrideCursor()
    if not ended:
        logger.warning("clone: could not close the idle 桌面分身")
        message(window, "没能关掉分身，请在分身窗口按右上角的 X 关掉再开始", error=True)
        return False
    logger.info("clone: closed the idle 桌面分身 for a run on this desktop")
    return True


@functools.lru_cache(maxsize=1)
def own_version() -> str:
    try:
        from src.config import runtime_version

        return str(runtime_version())
    except Exception:
        return ""


def clone_outdated() -> bool:
    """Outside: the tool open in the clone is another version than this one.

    The tool updates itself when it is opened again, while the one already
    open in the clone keeps running the old code from the updated folder
    (2026-10-09 review).  An idle one is closed and opened again before a
    task is handed to it.
    """
    if clone_desktop.in_clone():
        return False
    status = clone_desktop.read_status(FRESH_SECONDS)
    theirs = str((status or {}).get("version") or "")
    if not theirs:
        return False  # a tool from before versions were published
    mine = own_version()
    return bool(mine) and theirs != mine


def _request_job(
    window,
    task,
    run_mode: str | None,
    auto: dict | None = None,
    stages: list[int] | None = None,
    items: list[str] | None = None,
) -> None:
    """No window is 打开就自动跑 on the desktop: the clone must not take it
    for a press, which skips the wait after a failure (#153).  ``auto``:
    打开就自动跑 / 定时启动 sent it (see :func:`auto_start`)."""
    extra = {} if stages is None else {"stages": list(stages)}
    if items is not None:
        extra["items"] = list(items)
    if window is None or auto is not None:
        scheduled = (auto or {}).get("scheduled")
        if scheduled is not None:
            extra["scheduled"] = scheduled
        clone_desktop.request_job(str(task.name), run_mode, by_player=False, **extra)
    else:
        clone_desktop.request_job(str(task.name), run_mode, **extra)


def restart_outdated_clone(window, task, run_mode: str | None = None) -> bool:
    """Outside: an idle clone with an older tool is closed and opened again for ``task``."""
    if task is None or not clone_outdated() or busy_in_clone():
        return False
    return open_clone(window, task, run_mode)


def _end_outdated_clone(window) -> bool:
    logger.info("clone: the tool in the 桌面分身 is an older version, closing it")
    if clone_desktop.end_clone():
        return True
    message(window, "没能关掉分身，请在分身窗口按右上角的 X 关掉再开始", error=True)
    return False


def open_clone(
    window,
    task=None,
    run_mode: str | None = None,
    auto: dict | None = None,
    stages: list[int] | None = None,
    items: list[str] | None = None,
) -> bool:
    """Open the clone and start the tool in it; with ``task``, it runs that task.

    ``auto``: 打开就自动跑 / 定时启动 sent it, nobody pressed (:func:`auto_start`).
    ``stages``: 塔洛斯's ticked stages, for the run in the clone.
    ``items``: the only items 一键日常 does there (每日结算's 只跑这项)."""
    global _launch
    if not clone_desktop.ready():
        message(window, "桌面分身还没设置好，请先到「使用说明」的「桌面分身」按「第一次设置」", error=True)
        return False
    if clone_outdated() and not busy_in_clone() and not _end_outdated_clone(window):
        return False
    if (
        task is not None
        and clone_desktop.viewer_running()
        and hand_to_clone(window, task, run_mode, auto, stages, items)
    ):
        # Already open with the tool in it: opening the viewer again only
        # showed 「桌面分身已經開著了」 (Leo 2026-10-07).
        return True
    if auto is None and game_on_desktop() and not _open_beside_desktop_game(window):
        logger.info("clone: not opened, the game is open on the desktop")
        return False
    if task is not None:
        _request_job(window, task, run_mode, auto, stages, items)
    else:
        clone_desktop.clear_job()
    opened = clone_desktop.open_viewer()
    if clone_desktop.open_paused:
        logger.info(
            "clone: startup programs paused for the sign-in "
            f"{clone_desktop.open_paused}" + ("" if opened else ", put back (not opened)")
        )
    if not opened:
        clone_desktop.clear_job()
        if clone_desktop.open_failure.get("why") == "declined":
            message(window, "没有打开分身（Windows 的确认按了「否」）", error=True)
        elif clone_desktop.open_failure.get("why") == "startup-pause":
            logger.warning(
                "clone: startup programs not paused in the real registry "
                f"{clone_desktop.open_failure.get('names')}, clone not opened"
            )
            message(
                window,
                "没有打开分身：没能暂停开机自启的程序（如 Steam），开分身会把桌面上的 Steam 挤下线",
                error=True,
            )
        else:
            message(
                window,
                tf(
                    "分身程序打不开，可能被防毒软件挡住了：请在防毒软件把 {folder} 设为信任，再按一次「开始」",
                    folder=str(clone_desktop.DATA_DIR),
                ),
                error=True,
            )
        return False
    if _launch is None:
        _launch = _Launch()
    _launch.start(window, scheduled=(auto or {}).get("scheduled") is not None)
    return True


_startup_pause_timer: QTimer | None = None


def watch_paused_startup(parent) -> None:
    """Outside and in the clone: put the startup programs paused for the
    clone's sign-in back once it is over, also after a tool that closed
    halfway (Leo 2026-11-25: the clone's Steam made the desktop's quit)."""
    global _startup_pause_timer
    if _startup_pause_timer is not None:
        return
    guarded("clone startup pause", _restore_paused_startup)()
    _startup_pause_timer = QTimer(parent)
    _startup_pause_timer.timeout.connect(
        guarded("clone startup pause", _restore_paused_startup)
    )
    _startup_pause_timer.start(5000)


def _restore_paused_startup() -> None:
    restored = clone_desktop.restore_paused_startup_when_done()
    if restored:
        logger.info(f"clone: startup programs put back after the sign-in {restored}")


_job_timer: QTimer | None = None


def run_pending_job_soon() -> None:
    """In the clone, watch for a task a start button outside hands over."""
    global _job_timer, _startup_timer, _publish_timer
    if not clone_desktop.in_clone() or _job_timer is not None:
        return
    # Proof for next time (YES-BD2 #110): how the viewer started this tool.
    logger.info(
        f"clone: tool up in the clone (Administrator={clone_desktop.is_admin()}, "
        f"started with the clone flag={clone_desktop.launched_in_clone()})"
    )
    # Also covers a tool that was already open in the clone when the button was pressed.
    _job_timer = QTimer()
    _job_timer.timeout.connect(guarded("clone job check", _run_pending_job))
    _job_timer.start(5000)
    # Nothing is ever looked at or operated here: the tool outside shows and
    # controls the run (Leo, 2026-10-03 14:29: the window showed in the clone
    # when it was opened without a job).  Twice, for a slow first paint.
    QTimer.singleShot(1500, guarded("clone minimise", _get_out_of_the_way))
    QTimer.singleShot(5000, guarded("clone minimise", _get_out_of_the_way))
    # The tool outside shows this run and sends pause/stop (Leo, 2026-10-03 13:17).
    _hook_notices()
    _publish_timer = QTimer()
    _publish_timer.timeout.connect(guarded("clone publish", _publish))
    _publish_timer.start(1000)
    threading.Thread(
        target=clone_desktop.watch_closing, name="clone-closing", daemon=True
    ).start()
    clone_frozen_game.start(_note_run, _note_frozen_game, _frozen_game_ended, logger.warning)
    # Windows starts the user's startup programs (browser, Steam...) in the
    # clone too; close those there for the first few minutes (Leo, 2026-10-03).
    # Five minutes: live 2026-10-04 SoundSwitch started 125 s after sign-in.
    _startup_sweeps["left"] = 60
    _startup_timer = QTimer()
    _startup_timer.timeout.connect(guarded("clone startup sweep", _close_startup_programs))
    _startup_timer.start(5000)
    guarded("clone startup sweep", _close_startup_programs)()


_startup_timer: QTimer | None = None
_startup_sweeps = {"left": 0}


def _close_startup_programs() -> None:
    _startup_sweeps["left"] -= 1
    if _startup_sweeps["left"] <= 0 and _startup_timer is not None:
        _startup_timer.stop()
    closed = clone_desktop.close_startup_programs()
    if closed:
        logger.info(f"clone: closed startup programs {closed}")


_waiting_job: dict = {}
LOGIN_WAIT_SECONDS = 600
# A started job whose game never came up (live 2026-10-10 02:19: the game
# closed itself in the clone right after opening; the start timed out and the
# clone sat there with nothing running).  Past ok's start timeout (120 s) with
# no game and nothing run, the start is tried again, at most this many times.
_started_job: dict = {}
START_CHECK_SECONDS = 150
START_RETRIES = 2


# 停止 while ok's start_controller is still opening the game for a started
# job: it enables the task once the game is up, after the press (live 4K
# 2026-10-10: stopped 13:43:18, 领取常客圣石 started 13:43:42).  That task is
# stopped as soon as it shows up enabled, for as long as a start can take.
_cancelled_start: dict = {}


def _waiting_job_name() -> str:
    """The task waiting here for the auto-login ("" when none)."""
    job = _waiting_job
    if not job:
        return ""
    return str(getattr(job.get("task"), "name", "") or "")


# The auto-login keeps looking (and goes home) while this task waits for it,
# as for a waiting 一键日常 (live 2K 桌面分身 2026-12-18: it stopped looking
# after a minute and 回到主页 waited its full time).
login_waiters.register(_waiting_job_name)


def drop_waiting_job() -> bool:
    """停止: forget the task waiting here for the login, and the start that
    would be tried again; True when a task was waiting."""
    waited = bool(_waiting_job)
    _waiting_job.clear()
    _started_job.clear()
    _frozen_game.pop("task", None)  # not run again after the game reopens
    _run_seen["stopped"] = time.time()
    return waited


# The game froze when the clone's connection dropped and was ended
# (clone_frozen_game.py): what was going on then, until the window thread has
# opened the game again.  Written by that thread, so only whole values.
_frozen_game: dict = {}
# The last run the watch saw, and when; when 停止 was last pressed.
_run_seen: dict = {"task": None, "at": 0.0, "stopped": 0.0}
RETURN_HOME = "回到主页"
# Closing the game and opening it again takes about 2 minutes (2K 2026-12-28).
# ok's own notices about it (「Game Exited」 twice, 「Resolution 0x0 check
# failed」) look like errors outside; the player has been told what goes on.
REOPEN_NOTICE_SECONDS = 180.0
_reopening = {"until": 0.0}


def _note_run() -> None:
    """On the watch's thread, every second."""
    current = data.current_task()
    if current is not None and any(current is task for task in data.onetime_tasks()):
        _run_seen["task"], _run_seen["at"] = current, time.time()


def _started_at(task) -> float:
    return float(getattr(task, "start_time", 0) or 0)


def _note_frozen_game(game, dropped_at: float) -> None:
    """On the watch's thread, just before the frozen game is ended.

    A run that ended since the drop counts as cut off: it read a picture that
    stood still (2K 2026-12-25 02:04: 回到主页 「已回到主页」 on the frozen
    home page, 9 s before the game was known to be frozen).
    """
    since = dropped_at - 2 * clone_frozen_game.LOOK_SECONDS
    task = None
    if since > _run_seen["stopped"]:
        # That run took 0.13 s: also one started since, which no look saw.
        started = max(data.onetime_tasks(), key=_started_at, default=None)
        if started is not None and _started_at(started) >= since:
            task = started
        elif _run_seen["at"] >= since:
            task = _run_seen["task"]
    logger.warning(
        f"clone: the connection dropped and the game (pid {game.pid}) has not answered since,"
        f" ending it; running: {getattr(task, 'name', None)}, waiting: {_waiting_job_name() or None}"
    )
    _frozen_game.clear()
    _frozen_game["task"] = task
    _reopening["until"] = time.time() + REOPEN_NOTICE_SECONDS


def _frozen_game_ended(gone: bool) -> None:
    if gone:
        _frozen_game["ended"] = True
        logger.info("clone: the frozen game is closed")
        return
    _frozen_game.clear()
    _reopening["until"] = 0.0
    logger.warning("clone: the frozen game could not be closed")
    text = t("桌面分身断线后，游戏卡住不动了，工具也关不掉它。请关掉桌面分身，再重新打开")
    _tell_player(text, error=True)
    _publish_for_a_stuck_window_thread(text)


def _publish_for_a_stuck_window_thread(text: str, wait: float = 3.0) -> None:
    """Notices are kept and sent outside on the window thread, and a game that
    stays frozen can hold that thread for good (2K 2026-12-25 02:04, 10:19: the
    notice waited in its queue).  When nothing was written for ``wait``
    seconds, keep and write this one from here."""
    time.sleep(wait)
    try:
        if time.time() - clone_desktop.STATUS_FILE.stat().st_mtime < wait - 0.5:
            return
    except OSError:
        pass
    try:
        remember_notice(text, t("桌面分身"), True, True)
        _kept_ahead["text"] = text
        clone_desktop.write_atomic(
            clone_desktop.STATUS_FILE,
            json.dumps(run_status(), ensure_ascii=False).encode("utf-8"),
        )
        logger.warning("clone: the window thread stands still, the notice was sent without it")
    except Exception as exc:
        logger.warning(f"clone: the notice was not sent outside ({exc})")


def _tell_player(text: str, error: bool = False) -> None:
    """Shown in the clone and, by the clone notices, on the player's desktop."""
    try:
        from ok.core.events import communicate

        communicate.notification.emit(text, t("桌面分身"), error, True, "start", None, None)
    except Exception as exc:
        logger.warning(f"clone: the notice was not sent ({exc})")


def _open_after_frozen_game() -> bool:
    """The frozen game is closed: open it again.  True while that is on.

    一键日常, 周常 and 自动钓鱼 open a closed game themselves and go on where
    they were.  推剧情 only goes on in the story, so it is started again.  Any
    other task is not: started over it could spend twice, so the player is told
    to press 开始 again.
    """
    if not _frozen_game.get("ended"):
        return False
    if data.busy():
        return True  # the run notices that the game is gone and ends or reopens it
    from src.ui.shell import actions

    from src.compat.start_watchdog import start_in_progress

    task = _frozen_game.get("task")
    _frozen_game.clear()
    if actions.game_running() or (
        getattr(task, "_start_after_login", False) and start_in_progress()
    ):
        # The run opens it.  One that only waits for the login (自动魂之盘)
        # does not: the game is opened for it below.
        _tell_player(t("桌面分身断线后，游戏卡住不动了。工具已经关掉它，正在重新打开"))
        return False
    if _waiting_job or data.waiting_for_login() or getattr(task, "_start_after_login", False):
        # A run that waits for the login goes on waiting, for the new game.
        login = _login_task()
        log_in_this_run()
        if login is not None:
            login._reset_login_state("分身断线后游戏卡住，已关掉重开，重新自动登录。")
        if _waiting_job:
            _waiting_job["until"] = time.time() + LOGIN_WAIT_SECONDS
        actions.wake_login()
        _open_game_only()
        _tell_player(t("桌面分身断线后，游戏卡住不动了。工具已经关掉它，正在重新打开"))
        return True
    if clone_desktop.JOB_FILE.exists():
        return False  # the player just started something else, that opens it
    _started_job.clear()
    name = str(getattr(task, "name", "") or "")
    again = bool(getattr(task, "starts_again_after_freeze", False))
    clone_desktop.request_job(name if again else RETURN_HOME, by_player=False)
    if name and not again and name != RETURN_HOME:
        _tell_player(
            tf(
                "桌面分身断线后，游戏卡住不动了。工具已经关掉它，正在重新打开。「{task}」没有做完，回到主页后请再按一次开始",
                task=data.tr(name),
            )
        )
    else:
        _tell_player(t("桌面分身断线后，游戏卡住不动了。工具已经关掉它，正在重新打开"))
    return False


def _login_pending() -> bool:
    login = _login_task()
    if login is None or not getattr(login, "_enabled", False):
        return False
    return not getattr(login, "_finished", False)


def _login_task():
    try:
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        return data.executor().get_task_by_class(AutoLoginTask)
    except Exception:
        return None


def _login_waits_on_terms() -> bool:
    """The auto-login stands on the game's 使用条款 dialog, waiting for the
    player to agree (it never presses there)."""
    return _login_waits("waiting_on_terms")


def _login_waits_on_sign_in() -> bool:
    """The same on the page that asks for the game account."""
    return _login_waits("waiting_on_sign_in")


def _login_waits(name: str) -> bool:
    waits = getattr(_login_task(), name, None)
    try:
        return bool(callable(waits) and waits())
    except Exception:
        return False


def terms_job_text(task_name: str) -> str:
    """The clone job given up on the terms dialog: what the player reads."""
    return tf(
        "「{task}」没有开始：游戏停在「同意《棕色尘埃2》使用条款」的画面，等了 {minutes} 分钟没人同意。"
        "这要你本人同意，工具不会替你按，也不会按 Esc（这个画面按 Esc 游戏会直接关掉）。"
        "请在桌面分身里勾「全部同意」再按「开始游戏」，然后重新开始",
        task=data.tr(task_name),
        minutes=str(LOGIN_WAIT_SECONDS // 60),
    )


def sign_in_job_text(task_name: str) -> str:
    """The clone job given up on the account sign-in page."""
    return tf(
        "「{task}」没有开始：游戏停在登录账号的画面，等了 {minutes} 分钟没人登录。"
        "工具不会替你登录，也不会碰你的账号。请在桌面分身的游戏里自己登录，然后重新开始",
        task=data.tr(task_name),
        minutes=str(LOGIN_WAIT_SECONDS // 60),
    )


def _drop_job_on_terms(task) -> None:
    _drop_waiting_job(task, terms_job_text(str(getattr(task, "name", "") or "")))


def _drop_waiting_job(task, why: str) -> None:
    """The job is not started on a screen only the player can answer: say why
    (the tray notice is shown outside too, clone notices) and end a 定时启动
    run as failed."""
    name = str(getattr(task, "name", "") or "")
    logger.warning(f"clone job: not started, {why}")
    _started_job.clear()
    try:
        from src.utils import scheduled_start

        scheduled_start.mark_run_pending(False)
    except Exception:
        pass
    try:
        from ok.core.events import communicate

        communicate.notification.emit(why, data.tr(name) or None, True, True, "start", None, None)
    except Exception as error:
        logger.warning(f"clone job: the notice was not sent ({error})")


def _run_pending_job() -> None:
    from src.ui.shell import actions

    if _open_after_frozen_game():
        return
    if _check_started_job():
        return
    if data.busy():
        return
    if _waiting_job:
        task, run_mode = _waiting_job["task"], _waiting_job["run_mode"]
        by_player = _waiting_job.get("by_player", True)
        waiting = _login_pending() or not actions.game_running()
        if waiting and time.time() < _waiting_job["until"]:
            return
        _waiting_job.clear()
        if waiting and _login_waits_on_sign_in():
            _drop_waiting_job(task, sign_in_job_text(str(getattr(task, "name", "") or "")))
            return
        if waiting and _login_waits_on_terms():
            # Live 4K 桌面分身 2026-12-06: after the ten minutes 领取邮件
            # started anyway, its way home pressed Esc on this dialog and the
            # game closed.  Nothing runs on it; the player is told why.
            _drop_job_on_terms(task)
            return
    else:
        if not clone_desktop.JOB_FILE.exists():
            return
        job = clone_desktop.take_job(WAIT_SECONDS)
        if job is None:
            return
        task = data.task_by_name(job.get("task", ""))
        if task is None:
            logger.warning(f"clone job: no task named {job.get('task')!r}")
            return
        run_mode = job.get("run_mode")
        by_player = job.get("by_player", True) is not False
        _take_stages(task, job.get("stages"))
        _take_scheduled(job.get("scheduled"))
        _take_items(job.get("items"))
        _reload_settings()
        log_in_this_run()
        actions.rearm_login_for_closed_game()
        actions.wake_login()
        relogin_guard.guard.start_over()  # a start by the player, as in actions.start
        # A batch waits for the login itself; a single task would start on the
        # title screen (live 2026-10-04: 跑图路线测试 failed 进入卡带失败).
        single = task.name not in (data.DAILY_BATCH, data.WEEKLY_BATCH)
        opening = single and not actions.game_running()
        if opening:
            # Nothing opens the game before the task starts, so the login
            # waited its full ten minutes and the task then started on the
            # title screen (live 4K 2026-10-09).  Open the game now; the
            # auto-login runs once it is up.  The task waits here, not in
            # ok's start, so 停止 meanwhile cancels it (finding 43).
            logger.info(f"clone job: opening the game before {task.name}")
            _open_game_only()
        elif single and _login_pending() and _executor_paused():
            # Live 4K 桌面分身 2026-12-11 (自动钓鱼): the game was already up,
            # so nothing started the paused executor and the auto-login never
            # ran; the task waited its full ten minutes.  Start the executor
            # (the game stays as it is) so the login can see the screen.
            logger.info(f"clone job: the game is up but nothing runs, starting the auto-login before {task.name}")
            _open_game_only()
        if single and (opening or _login_pending()):
            _waiting_job.update(
                task=task,
                run_mode=run_mode,
                by_player=by_player,
                until=time.time() + LOGIN_WAIT_SECONDS,
            )
            logger.info(f"clone job: {task.name} waits for the game and the auto-login")
            return
    logger.info(f"clone job: starting {task.name}")
    _get_out_of_the_way()
    _cancelled_start.clear()
    _started_job.clear()
    _started_job.update(
        task=task, run_mode=run_mode, by_player=by_player, at=time.time(), tries=0, seen=False
    )
    # A press on the desktop, unless 打开就自动跑 there handed it over.
    actions.start(task, None, run_mode, by_player=by_player)


def _take_stages(task, stages) -> None:
    """塔洛斯 started from its page outside: the stages ticked there (Leo
    2026-11-19 「這個也要能在桌面分身跑」).  None: the stages not cleared."""
    if not hasattr(task, "chosen_stages"):
        return
    if isinstance(stages, list) and all(isinstance(stage, int) for stage in stages) and stages:
        task.chosen_stages = sorted(stages)
    else:
        task.chosen_stages = None


def _take_items(items) -> None:
    """每日结算's 只跑这项 pressed outside: 一键日常 does only these here."""
    if isinstance(items, list) and items:
        from src.utils import scheduled_start

        scheduled_start.set_run_tasks([str(item) for item in items])


def _take_scheduled(scheduled) -> None:
    """定时启动 sent this job from outside: its own items, settings and
    做完关闭游戏 / 做完关机 apply to the run here, as on the desktop."""
    if not isinstance(scheduled, dict):
        return
    from src.utils import scheduled_start

    tasks = scheduled.get("tasks")
    settings = scheduled.get("settings")
    scheduled_start.mark_run_pending(
        True,
        tasks=list(tasks) if isinstance(tasks, list) else None,
        settings=settings if isinstance(settings, dict) else None,
    )
    try:
        scheduled_start.queued = max(0, int(scheduled.get("queued") or 0))
    except (TypeError, ValueError):
        scheduled_start.queued = 0
    logger.info("clone job: started by 定时启动")


def _check_started_job() -> bool:
    """True when the started job was just tried again."""
    from src.ui.shell import actions

    if not _started_job:
        return False
    task = _started_job["task"]
    running = (
        data.busy() or data.waiting_for_login() or task in data.onetime_tasks() and task.enabled
    )
    # A task that ran and ended between two checks (5 s) was never seen
    # running: 回到主页 on the home screen takes about a second, and the tool
    # here then said 「正在打开游戏」 for ten minutes (live 4K clone
    # 2026-12-06 09:50).  ok stamps start_time when it picks the task up.
    if running or _ran_since_started(task):
        _started_job["seen"] = True
    if running:
        return False
    if _started_job["seen"]:
        _started_job.clear()  # it ran and ended
        return False
    if time.time() - _started_job["at"] < START_CHECK_SECONDS or actions.game_running():
        return False
    if _started_job["tries"] >= START_RETRIES:
        logger.warning(f"clone job: the game did not open, {task.name} not started")
        _started_job.clear()
        return False
    _started_job["tries"] += 1
    _started_job["at"] = time.time()
    logger.warning(
        f"clone job: the game did not open, trying again ({_started_job['tries']}) {task.name}"
    )
    log_in_this_run()
    actions.start(
        task, None, _started_job["run_mode"], by_player=_started_job.get("by_player", True)
    )
    return True


def _ran_since_started(task) -> bool:
    """ok's executor stamps start_time when it picks the task up: a stamp
    from after this start means it ran, even if it already ended."""
    try:
        return float(getattr(task, "start_time", 0) or 0) >= float(_started_job.get("at") or 0)
    except (TypeError, ValueError):
        return False


def _executor_paused() -> bool:
    """ok's executor is not running its trigger tasks (the auto-login)."""
    try:
        return bool(getattr(data.executor(), "paused", False))
    except Exception:
        return False


def _open_game_only() -> None:
    """Start the game (and the trigger tasks, the auto-login among them)
    without a one-time task."""
    try:
        data.og().app.start_controller.start(None)
    except Exception as error:
        logger.warning(f"clone job: opening the game failed: {error}")


def _reload_settings() -> None:
    """Take the settings the tool outside saved before running its job here."""
    configs = [getattr(task, "config", None) for task in data.onetime_tasks() + data.trigger_tasks()]
    global_config = getattr(data.executor(), "global_config", None)
    configs += list((getattr(global_config, "configs", None) or {}).values())
    for config in configs:
        if config is None:
            continue
        try:
            clone_desktop.reload_config(config)
        except Exception as error:
            logger.warning(f"clone job: reloading {getattr(config, 'config_file', '?')} failed: {error}")


def _get_out_of_the_way() -> None:
    """Minimise this tool's windows in the clone so the game is the front window.

    Live 2026-10-03: with the tool's window over the game in the clone, wheel,
    drag and key input went to the tool (爛装分解, 精炼, 镜中之战 and 跑商
    failed), and Leo wants to watch the run outside anyway.
    """
    from PySide6.QtWidgets import QApplication

    for widget in QApplication.topLevelWidgets():
        if widget.isWindow() and widget.isVisible() and not widget.isMinimized():
            widget.showMinimized()


_publish_timer: QTimer | None = None
_last_status = {"running": False}


def _game_window() -> int | None:
    import win32gui

    found: list[int] = []

    def visit(hwnd, _):
        if not (
            win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "UnityWndClass"
        ):
            return
        # By title, or by the game's exe for clients whose title differs
        # (Leo 2026-10-06: it must work on other players' PCs too).
        if win32gui.GetWindowText(hwnd) == "BrownDust II" or _is_game_process(hwnd):
            found.append(hwnd)

    win32gui.EnumWindows(visit, None)
    return found[0] if found else None


def _game_hung(hwnd) -> bool:
    """Windows marks the game window 「没有响应」."""
    from src.tasks.BaseBD2Task import _game_hung as hung

    return bool(hung([hwnd]))


def _is_game_process(hwnd) -> bool:
    try:
        import psutil
        import win32process

        _thread, pid = win32process.GetWindowThreadProcessId(hwnd)
        return psutil.Process(pid).name().lower() == "browndust ii.exe"
    except Exception:
        return False


# No Alt+Enter in the clone any more (player 2026-12-05: 「怎么会把我游戏搞全屏，
# 怎么设置都换不回来窗口化」): it changed the game's own 画面模式, put it back
# to fullscreen after the player chose 窗口模式, and the game most likely keeps
# it on the normal desktop too (the clone signs in as the same Windows user).  A windowed game that does not fit the clone's screen is laid
# over it only while a run goes, and given back after
# (game_size.cover_clone_screen).


_play_games_check = {"at": 0.0}


def _close_play_games_error() -> None:
    """Once the game window is up, close Play Games' SE102 launcher in the clone."""
    if time.time() - _play_games_check["at"] < 5 or _game_window() is None:
        return
    _play_games_check["at"] = time.time()
    was_waiting = clone_desktop.play_games_waiting
    closed = clone_desktop.close_play_games_launcher()
    if closed:
        logger.info(f"clone: closed Google Play Games launcher (SE102) {closed}")
    if clone_desktop.play_games_waiting and not was_waiting:
        logger.info("clone: Google Play Games is still starting the game, left open for now")


_remote_tool_check = {"at": 0.0}


def _close_remote_tools() -> None:
    """In the clone, close remote-control programs started there, so a remote
    view of this PC stays on the real desktop (player via Leo 2026-12-04)."""
    if time.time() - _remote_tool_check["at"] < 5:
        return
    _remote_tool_check["at"] = time.time()
    left: list[str] = []
    closed = clone_desktop.close_remote_tools(left)
    if closed:
        logger.info(
            f"clone: closed remote-control programs started in the clone {closed},"
            " so remote control stays on the real desktop"
        )
    if left:
        # YES-BD2 #116: its service keeps starting it here; closing it again
        # would only take the PC offline for remote control.
        logger.warning(
            f"clone: remote-control program {left} came back in the clone"
            f" {clone_desktop.REMOTE_RESPAWN_TIMES} times after being closed;"
            " left open from now on (its service only runs it in the newest sign-in)"
        )
        remember_notice(remote_tool_left_text(left[0]), t("桌面分身"), False, True)


def remote_tool_left_text(program: str) -> str:
    """The remote tool's service keeps putting it in the clone (YES-BD2 #116)."""
    return tf(
        "远控软件（{program}）的服务一直把它开在分身里，关掉它这台电脑就会显示离线，所以分身开着时不再关它，这期间远控看到的会是分身画面。想远控主桌面：先关掉桌面分身，再重新打开远控软件（或重启它的服务）",
        program=program,
    )


def _publish() -> None:
    """In the clone: write the run state and a small game picture for the tool outside."""
    try:
        _close_play_games_error()
    except Exception as exc:
        logger.debug(f"clone Play Games check failed: {exc}")
    try:
        _close_remote_tools()
    except Exception as exc:
        logger.debug(f"clone remote-control check failed: {exc}")
    try:
        _apply_control()
        status = run_status()
        clone_desktop.write_atomic(
            clone_desktop.STATUS_FILE, json.dumps(status, ensure_ascii=False).encode("utf-8")
        )
        _last_status["running"] = status["running"]
    except Exception as exc:
        logger.debug(f"clone publish failed: {exc}")
    if _last_status.get("running"):
        try:
            _keep_game_in_front()
        except Exception as exc:
            logger.debug(f"clone front check failed: {exc}")
    try:
        _resume_after_window_pause()
    except Exception as exc:
        logger.debug(f"clone resume check failed: {exc}")


def _resume_after_window_pause() -> None:
    """In the clone: ok paused the run because the game was minimized; once
    the game window is back (not minimized), start the executor again."""
    if not _window_pause["at"]:
        return
    if not _executor_paused():
        _window_pause["at"] = 0.0  # started again some other way
        return
    import win32gui

    game = _game_window()
    if game is None:
        return
    if win32gui.IsIconic(game):
        if _game_hung(game):
            return  # asking a frozen window would freeze this thread too
        from src.tasks.BaseBD2Task import _set_foreground_attached

        _set_foreground_attached(game)
        return  # looked at again on the next round
    _window_pause["at"] = 0.0
    logger.info("clone: the game was minimized and ok paused the run; the game is back, run started again")
    data.executor().start()


_front_check = {"at": 0.0}


def _keep_game_in_front() -> None:
    """In the clone during a run: nothing else stays in front of the game.

    Wheel, drag and key input are real input there and go to the front
    window; a window over the game (the tool itself, a startup program, an
    updater, Play Games' SE102) made them miss (live 2026-10-03/04).  Each of
    those was fixed one by one; this catches whatever comes next.  Nobody
    works inside the clone, so taking the front back is always safe.
    """
    if time.time() - _front_check["at"] < 2.0:
        return
    _front_check["at"] = time.time()
    if _login_pending():
        return  # signing in may need the launcher or a browser in front
    import win32gui
    import win32process

    game = _game_window()
    if game is None:
        return
    front = win32gui.GetForegroundWindow()
    root = win32gui.GetAncestor(front, 2) if front else 0  # GA_ROOT
    if root == game or _game_hung(game):
        # Asking a frozen window for the front waits for it: this thread, and
        # the tool with it, stood still (2K 2026-12-24 13:03).
        return
    if front:
        _thread, pid = win32process.GetWindowThreadProcessId(front)
        _thread, game_pid = win32process.GetWindowThreadProcessId(game)
        if pid == game_pid:
            return  # the game's own window (a dialog of it)
        name = ""
        try:
            import psutil

            name = psutil.Process(pid).name()
        except Exception:
            pass
        if name.lower() == "browndust2starter.exe":
            return  # the game's launcher, e.g. while it updates
        seen = (name or pid, win32gui.GetWindowText(front))
        if _front_check.get("seen") != seen:
            _front_check["seen"] = seen
            logger.info(f"clone: {seen[0]} 「{seen[1]}」 was in front of the game, game brought back")
    from src.tasks.BaseBD2Task import _set_foreground_attached

    _set_foreground_attached(game)


# ------------------------------------------------------- notices from the clone
#
# A run's notification (「要你自己做」, 卡住了, 战斗输了…) is a Windows toast in
# the session that shows it: in the clone that is the clone's own desktop,
# which nobody looks at (player 2026-12-03 「桌面分身推剧情卡住了需要手操不会推送
# 通知」).  The tool in the clone keeps its last few in the status it
# publishes; the tool outside shows each new one once, as its own.

NOTICE_KEEP_SECONDS = 300.0
NOTICE_MAX = 5
_notices: list[dict] = []
_notices_lock = threading.Lock()
_notices_hooked = {"on": False}


# ok pauses its executor when the game window is minimized or off screen
# (hwnd_window: 「Paused because game window is minimized or out of screen!」).
# In the clone nobody can press 开始 again: 4K 12-19 the fishing run stayed
# paused after the game was minimized there, though the clone had brought the
# game back within 3 s.  Only a pause of that kind is undone here.
WINDOW_PAUSE_TEXT = "Paused because game window is minimized or out of screen!"
_window_pause = {"at": 0.0}
# A notice kept by _publish_for_a_stuck_window_thread; the same one still
# waits in the window thread's queue.
_kept_ahead = {"text": ""}


def _says_the_game_is_gone(message: str) -> bool:
    """ok's own words for a closed game and for a window that is not up yet."""
    return message == "Game Exited" or "0x0" in message


def remember_notice(message, title=None, error=False, tray=False, *_rest) -> None:
    """In the clone: a notification the run sent (ok's communicate.notification).

    Only the tray ones: those are the ones a task sends with notify=True; the
    small in-window notes (开始/暂停成功) stay in the clone."""
    if str(message or "") == WINDOW_PAUSE_TEXT:
        _window_pause["at"] = time.time()
    if message and str(message) == _kept_ahead["text"]:
        _kept_ahead["text"] = ""  # the queued one, now that the thread goes on
        return
    if not tray or not str(message or "").strip():
        return
    if time.time() < _reopening["until"] and _says_the_game_is_gone(str(message)):
        logger.info(f"clone: not told outside while the game reopens: {message}")
        return
    with _notices_lock:
        now = time.time()
        if _notices and now <= _notices[-1]["at"]:
            now = _notices[-1]["at"] + 0.001  # each one its own time, the key outside
        _notices.append(
            {"at": now, "message": str(message), "title": str(title or ""), "error": bool(error)}
        )
        del _notices[:-NOTICE_MAX]


def recent_notices(now: float | None = None) -> list[dict]:
    now = time.time() if now is None else now
    with _notices_lock:
        return [dict(n) for n in _notices if now - n["at"] < NOTICE_KEEP_SECONDS]


def _hook_notices() -> None:
    if _notices_hooked["on"]:
        return
    try:
        from ok.core.events import communicate

        communicate.notification.connect(remember_notice)
        _notices_hooked["on"] = True
    except Exception as exc:
        logger.warning(f"clone: notices not hooked ({exc})")


def run_status() -> dict:
    from src.tasks import run_report
    from src.tasks.BaseBD2Task import task_info_snapshot

    report = run_report.active()
    current = data.current_task()
    shown = current
    if report is not None:
        key = report.get("current")
        for child in data.batch_children(data.task_by_name(report.get("label") or "")):
            if child.key == key:
                shown = child.task
                break
    info = task_info_snapshot(shown) if shown is not None else {}
    login = None
    if report is None and any(current is each for each in data.trigger_tasks()):
        # The auto-login's checks come and go before the run: the name and the
        # clock outside jumped between the two (live 2K 2026-12-22).
        login, current = current, None
    stage = ""
    for key in ("当前阶段", "状态"):
        text = str(info.get(key) or "").strip()
        if text and text != "-":
            stage = text
            break
    # A started batch waits, not current, while the auto-login runs first;
    # the tool outside should already show the run then.
    queued = next((task for task in data.onetime_tasks() if task.enabled), None)
    if current is None and report is None and queued is not None:
        current = queued
    if current is None and report is None and _waiting_job:
        current = _waiting_job["task"]
        stage = stage or "等待自动登录完成"
    if current is None and report is None:
        # Between the auto-login's checks nothing is current: the run outside
        # went "ended" and back, and its PC was let sleep (live 2026-10-10).
        waiting = next(
            (task for task in data.onetime_tasks() if getattr(task, "_start_after_login", False)),
            None,
        )
        if waiting is not None:
            current = waiting
            stage = stage or "等待自动登录完成"
    if current is None and report is None and _started_job:
        # The game is opening (or opened again): the run is on its way.
        current = _started_job["task"]
        stage = stage or "正在打开游戏"
    current = current or login
    return {
        "at": time.time(),
        "version": own_version(),
        "running": current is not None or report is not None,
        "report": report,
        "task": str(getattr(current, "name", "") or ""),
        "paused": bool(getattr(current, "paused", False)),
        # 推剧情 waits for the player without a pause (their step, a lost
        # battle): the tool outside keeps its 「需要你」 card up meanwhile.
        "waiting": bool(getattr(current, "waiting_for_player", False)),
        "started": getattr(current, "start_time", 0) or None,
        "stage": stage,
        "log": str(info.get("Log") or "").strip(),
        # What the task counts (自动钓鱼 钓到几条, 收竿): its page outside shows it.
        "info": {
            str(key): value if isinstance(value, (int, float)) else str(value)[:200]
            for key, value in info.items()
            if key not in ("当前阶段", "状态", "Log")
        },
        "game": bool(data.game_window()["connected"]),
        "notices": recent_notices(),
    }


def _stop_cancelled_start() -> None:
    from src.ui.shell import actions

    task = _cancelled_start.get("task")
    if task is None:
        return
    if time.time() > _cancelled_start["until"]:
        _cancelled_start.clear()
    elif task.enabled:
        logger.info(f"clone: {task.name} came up after 停止, stopped")
        _cancelled_start.clear()
        actions.stop(task)


def _apply_control() -> None:
    _stop_cancelled_start()
    command = clone_desktop.take_control()
    if command is None:
        return
    from src.ui.shell import actions

    logger.info(f"clone: {command} from the tool outside")
    current = data.current_task()
    if current not in data.onetime_tasks():
        # Nothing runs yet (the login wait), or only the auto-login check:
        # a stop cancels the waiting or queued run, never the saved 自动登录游戏,
        # and a trigger's pause would pause the whole executor.
        if command == "stop":
            starting = _started_job.get("task")
            actions.stop(next((task for task in data.onetime_tasks() if task.enabled), None))
            if starting is not None and not starting.enabled:
                _cancelled_start.update(task=starting, until=time.time() + START_CHECK_SECONDS)
        else:
            logger.info(f"clone: {command} ignored, nothing is running yet")
        return
    if command == "stop":
        actions.stop(current)
    elif command == "pause" and not current.paused:
        current.pause()
    elif command == "resume" and current.paused:
        current.unpause()


# ------------------------------------------------------------ outside the clone

FRESH_SECONDS = 5.0


class RemoteTask:
    """The task running in the clone, shaped like a task for the pages outside."""

    def __init__(self, status: dict):
        self.status = status
        self.name = status.get("task") or ""
        self.paused = bool(status.get("paused"))
        self.start_time = status.get("started") or 0
        self.info = dict(status.get("info") or {})
        self.info.update({"状态": status.get("stage") or "", "Log": status.get("log") or ""})
        self.remote = True

    def info_snapshot(self) -> dict:
        return dict(self.info)


def remote_task() -> RemoteTask | None:
    """Outside the clone: the run in the clone while it is going, else None."""
    if clone_desktop.in_clone():
        return None
    status = clone_desktop.read_status(FRESH_SECONDS)
    if status is None or not status.get("running"):
        return None
    return RemoteTask(status)


def game_in_clone() -> bool:
    """Outside the clone: the game is open in there (a run or not)."""
    if clone_desktop.in_clone():
        return False
    return bool((clone_desktop.read_status(FRESH_SECONDS) or {}).get("game"))


def active_run() -> tuple[dict | None, object]:
    """(report, task) of the run in this tool, else of the run in the 桌面分身."""
    from src.tasks import run_report

    report, task = run_report.active(), data.current_task()
    if report is None and task is None:
        remote = remote_task()
        if remote is not None:
            return remote.status.get("report"), remote
    return report, task


_notice_watch: dict = {"timer": None, "since": None}
NOTICE_CHECK_MS = 1000


def new_notices(status: dict | None, since: float) -> list[dict]:
    """The clone's notices after ``since``, oldest first."""
    found = []
    for notice in (status or {}).get("notices") or []:
        try:
            at = float(notice.get("at", 0))
        except (AttributeError, TypeError, ValueError):
            continue
        if at > since and str(notice.get("message") or "").strip():
            found.append(notice)
    return sorted(found, key=lambda notice: float(notice["at"]))


def relay_notices(window) -> int:
    """Outside: show the clone's new notices here (toast + note), each once.

    Notices from before this tool started watching are not shown again."""
    if clone_desktop.in_clone():
        return 0
    since = _notice_watch["since"]
    if since is None:
        since = _notice_watch["since"] = time.time()
    shown = 0
    for notice in new_notices(clone_desktop.read_status(FRESH_SECONDS), since):
        _notice_watch["since"] = max(_notice_watch["since"], float(notice["at"]))
        text = str(notice["message"])
        logger.info(f"clone: notice from the 桌面分身 shown here: {text}")
        call = player_call.is_call(notice.get("title"))
        if window is not None:
            title = f"{t('桌面分身')} · {t(player_call.CALL_TITLE)}" if call else notice.get("title") or t("桌面分身")
            window.show_notification(text, title, error=bool(notice.get("error")), tray=True)
        if call:
            # The run in the clone waits for the player: sound + card here.
            from src.ui.shell import player_call_card

            player_call_card.call_from_clone(text)
        shown += 1
    return shown


def watch_clone_notices(window) -> None:
    """Outside: every second, show what the run in the clone notified."""
    if clone_desktop.in_clone() or _notice_watch["timer"] is not None:
        return
    _notice_watch["since"] = time.time()
    timer = QTimer(window)
    timer.timeout.connect(guarded("clone notices", lambda: relay_notices(window)))
    timer.start(NOTICE_CHECK_MS)
    _notice_watch["timer"] = timer


def remote_control(command: str) -> None:
    clone_desktop.send_control(command)


def log_remote_press(command: str, source) -> None:
    """Which press sent a 暂停/停止 to the run in the clone (button or key)."""
    logger.info(f"clone: {command} sent to the 桌面分身 ({source if isinstance(source, str) else 'button'})")


def front_is_ours() -> bool:
    """This tool's window or the 桌面分身 viewer is in front.

    The run in the clone leaves the PC free for other apps, and the 暂停/停止
    keys are global: pressed in another app they paused the run unseen (live
    4K 2026-10-23, 活动每日战斗 sat paused 10 minutes).  While the run is in
    the clone, the keys count only with the tool or the viewer in front."""
    try:
        import os

        import psutil
        import win32gui
        import win32process

        front = win32gui.GetForegroundWindow()
        if not front:
            return False
        _thread, pid = win32process.GetWindowThreadProcessId(front)
        if pid == os.getpid():
            return True
        return psutil.Process(pid).name().lower() == clone_desktop.VIEWER.name.lower()
    except Exception:
        return True  # cannot tell: the key works as before


def log_in_this_run() -> None:
    """The tool opens the game itself in the clone, so it must also log in.

    Turns 自动登录游戏 on for this run only; the saved setting stays as the
    user left it (live 2026-10-03: with it off, the run stopped on the title
    screen).
    """
    try:
        from src.tasks.trigger.AutoLoginTask import AutoLoginTask

        login = data.executor().get_task_by_class(AutoLoginTask)
    except Exception:
        return
    if login is None or getattr(login, "_enabled", False):
        return
    login._enabled = True
    if getattr(login, "_finished", False):
        login._reset_login_state("桌面分身：这次由工具自动登录。")
    logger.info("clone job: auto-login on for this run")


def message(window, text: str, error: bool = False) -> None:
    if window is None:
        # An automatic start: no window to show it in, the log keeps it.
        (logger.warning if error else logger.info)(f"clone: {text}")
        return
    from qfluentwidgets import InfoBar, InfoBarPosition

    show = InfoBar.warning if error else InfoBar.success
    show(
        t("桌面分身"),
        t(text),
        parent=window,
        position=InfoBarPosition.TOP,
        duration=8000 if error else 3000,
    )
