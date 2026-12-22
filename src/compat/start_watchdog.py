"""打开游戏的等待窗不再卡在「加载中」（YES-BD2 #56，2026-10-26）。

玩家勾了「打开就自动跑日常」：游戏开到 TOUCH TO START、工具也显示已连接，
ok-script 的「正在启动，N 秒后超时」却一直不结束，倒数完只换成「加载中」，
工具不按标题、不开跑，也没有报错。ok 的每一段等待都有上限，到时会报超时
并关掉等待窗；一直不关，表示启动流程的某一步本身没有返回（是哪一步，要
玩家的 ok-bd2.log 才能确定）。这里不猜是哪一步，对整个启动流程做三件事：

1. 每一步记进日志（「启动：等游戏视窗出现…」），慢的步骤记耗时。
2. 看门狗：某一步超过它的上限还没结束，日志写下卡在哪一步和当时的调用
   栈；游戏已经连上、截得到画面，就照常开跑（不再等那一步）；连不上，
   关掉等待窗，并用玩家看得懂的话说卡在哪一步。卡住的那一步之后若又
   返回，它的通知不再显示，之后再按开始也不会排在它后面。
3. 等待时间和重试次数由玩家在「设置 → 网络慢时的等待」调（
   src/utils/wait_settings.py）；等太久时先自动再等一轮，游戏已经开着就
   不再开一次。超时的讯息说等了多久、在等什么。

另外，等待窗更新时出了错，「完成」也一定会把等待窗关掉。

等待窗不再把工具锁死（玩家 2026-12-04：「启动失败后，会一直卡这里，什么都操
作不了，只能退出软件」）。ok 的等待窗是盖住整个视窗的遮罩，没有任何按钮；
一次开始最长会等「等游戏视窗出现」+「等游戏可以截图」各一轮，再自动多等一
轮（预设 180 秒 × 2 × 2，约 12 分钟），倒数每一段都重新开始，玩家只能关掉工
具。现在：

4. 等待窗上有「取消」：这次启动马上停下（ok 两段等待里的 sleep 会结束这次启
   动），等登录的一键日常/周常也一起取消，等待窗关掉，并说已经取消。
5. 等待窗开着、却已经没有任何启动在进行（不管是哪种原因漏掉了「完成」），
   几秒后自动关掉，日志写一行。
"""

from __future__ import annotations

import threading
from functools import wraps
from importlib import import_module
from time import monotonic

from ok import Logger

from src.utils import thread_stacks, wait_settings

logger = Logger.get_logger(__name__)

_MARKER = "_ok_bd2_start_watchdog"

# Each step in the player's words.
STEP_REFRESH = "找游戏视窗"
STEP_LAUNCH = "打开游戏"
STEP_WINDOW = "等游戏视窗出现"
STEP_READY = "等游戏可以截图"
STEP_CHECK = "检查游戏画面"
STEP_CAPTURE = "截一张游戏画面"
STEP_RESIZE = "调整游戏窗口大小"
STEP_GPU = "检查显卡滤镜设定"
STEP_EXECUTOR = "开始执行任务"
WAIT_STEPS = (STEP_WINDOW, STEP_READY)
# How long one step may take before it counts as stuck.  The two waits stop
# themselves after the player's 打开游戏最长等多久; one look at the game takes
# well under a minute even on a slow PC (capture 5 s, frame check 8 s,
# resize 5 s).
WAIT_GRACE_SECONDS = 60.0
STEP_LIMIT_SECONDS = {
    STEP_REFRESH: 60.0,
    STEP_LAUNCH: 30.0,
    STEP_CHECK: 60.0,
    STEP_CAPTURE: 30.0,
    STEP_RESIZE: 30.0,
    STEP_GPU: 30.0,
    STEP_EXECUTOR: 30.0,
}
# Steps logged when they start; the others only when slow.
ANNOUNCED_STEPS = (STEP_LAUNCH, STEP_WINDOW, STEP_READY, STEP_GPU, STEP_EXECUTOR)
SLOW_STEP_SECONDS = 5.0
POLL_SECONDS = 1.0
READY_CHECK_SECONDS = 10.0
# 等游戏可以截图 ends early once the game has been gone this long.  The
# starter may close its first game window and open the game again (via
# Google Play Games): about 8 s without a game (live 2026-11-17).
GAME_GONE_SECONDS = 20.0

SETTING_HINT = "网络或电脑慢的话，可以在「设置 → 网络慢时的等待」把时间调长。"
TIMEOUT_MESSAGE = "打开游戏等了 {seconds} 秒，{what}。" + SETTING_HINT
STUCK_TAKEN_OVER = "打开游戏时「{step}」卡了 {seconds} 秒没反应；游戏已经连上，直接开始跑。"
STUCK_MESSAGE = (
    "打开游戏时「{step}」卡了 {seconds} 秒没反应，{state}，这次没有开始。"
    "请关掉游戏再按开始；还是一样的话，把「看日志」里的 ok-bd2.log 传给开发者。"
)
GAME_GONE_MESSAGE = (
    "游戏打开后又关掉了，这次没有开始。请再按一次开始；"
    "一直这样的话，先自己打开一次游戏，看看游戏有没有跳出错误。"
)
STATE_NOT_CONNECTED = "游戏也还没连上"
STATE_EXECUTOR = "任务没能开始执行"
CANCEL_BUTTON = "取消"
CANCELLED_TITLE = "打开游戏"
CANCELLED_MESSAGE = "已取消这次打开游戏，没有开始跑。要跑的话再按一次开始。"
# 等待窗开着却已经没有启动在进行：每隔这么久看一次，连续几次就关掉。
STALE_CHECK_MS = 2000
STALE_CHECKS = 2
WAITING_FOR = {
    STEP_WINDOW: "游戏视窗一直没出现",
    STEP_READY: "游戏还是截不到画面",
}


class StartRun:
    """One press of start, on the thread that runs it."""

    def __init__(self, controller, task, exit_after):
        self.controller = controller
        self.task = task
        self.exit_after = exit_after
        self.thread_ident = threading.get_ident()
        self.started_at = monotonic()
        self.lock = threading.Lock()
        self.steps: list[list] = []  # [name, since, limit]
        self.finished = False
        self.abandoned = False
        self.cancelled = False  # the player pressed 取消
        self.hold_timeouts = False
        self.held_timeout: str | None = None
        self.last_reason: str | None = None
        self.waited = 0.0
        self.game_gone_since: float | None = None
        self.game_gone = False

    # ------------------------------------------------------------- steps

    def enter(self, name: str) -> None:
        if name in WAIT_STEPS:
            limit = float(self.controller.start_timeout) + WAIT_GRACE_SECONDS
        else:
            limit = STEP_LIMIT_SECONDS.get(name, 60.0)
        with self.lock:
            self.steps.append([name, monotonic(), limit])
        if name in ANNOUNCED_STEPS:
            logger.info(f"启动：{name}…")

    def leave(self, name: str) -> None:
        with self.lock:
            for index in range(len(self.steps) - 1, -1, -1):
                if self.steps[index][0] == name:
                    _name, since, _limit = self.steps.pop(index)
                    break
            else:
                return
        took = monotonic() - since
        if name in WAIT_STEPS:
            self.waited = max(self.waited, took)
        if took >= SLOW_STEP_SECONDS:
            logger.info(f"启动：{name} 用了 {took:.0f} 秒")

    def stuck_step(self, now: float) -> tuple[str, float] | None:
        with self.lock:
            steps = list(self.steps)
        for name, since, limit in reversed(steps):  # the innermost first
            if now - since > limit:
                return name, now - since
        return None

    def current_wait(self) -> str | None:
        with self.lock:
            for name, _since, _limit in reversed(self.steps):
                if name in WAIT_STEPS:
                    return name
        return None

    # ------------------------------------------------------------ messages

    def timeout_message(self, step: str) -> str:
        if step == STEP_READY and self.game_gone:
            return GAME_GONE_MESSAGE
        what = WAITING_FOR.get(step, "还没准备好")
        if step == STEP_READY and self.last_reason:
            what = f"{what}（{self.last_reason}）"
        seconds = round(self.controller.start_timeout)
        return TIMEOUT_MESSAGE.format(seconds=seconds, what=what)


_runs: dict[int, StartRun] = {}
_runs_lock = threading.Lock()


def _run_here() -> StartRun | None:
    with _runs_lock:
        return _runs.get(threading.get_ident())


def _real_communicate():
    return import_module("ok.core.events").communicate


# ------------------------------------------------------------------ signals


class _StartingSignal:
    """``starting_emulator`` as the start thread sees it."""

    def __init__(self, signal):
        self._signal = signal

    def emit(self, done, error=None, seconds_left=0):
        run = _run_here()
        if run is not None:
            if run.abandoned:
                logger.info(f"启动：已经不等这次启动了，不再显示（{done}, {error}）")
                return
            wait = run.current_wait()
            if done and error and wait is not None:
                # The only error the two waits send: they timed out.
                if run.hold_timeouts:
                    run.held_timeout = wait
                    logger.info(f"启动：{wait} 超时（{run.last_reason or '-'}），先不报，再等一轮")
                    return
                error = run.timeout_message(wait)
                logger.warning(f"启动：{error}")
        self._signal.emit(done, error, seconds_left)

    def __getattr__(self, name):
        return getattr(self._signal, name)


class _StartSignals:
    def __init__(self, real):
        self._real = real
        self.starting_emulator = _StartingSignal(real.starting_emulator)

    def __getattr__(self, name):
        return getattr(self._real, name)


# ------------------------------------------------------------------ wrappers


class StartAbandoned(Exception):
    """A start the watchdog gave up on goes no further once its stuck step
    returns: no more resizing, frames or task start behind the run that
    took over.  ok catches it like any start error (the message is dropped)."""


def _step(name: str, method):
    @wraps(method)
    def wrapper(*args, **kwargs):
        run = _run_here()
        if run is None:
            return method(*args, **kwargs)
        if run.abandoned:
            raise StartAbandoned(f"这次启动已经不等了（{name}）")
        run.enter(name)
        try:
            return method(*args, **kwargs)
        finally:
            run.leave(name)

    return wrapper


def _wrap_do_start(original):
    @wraps(original)
    def do_start_watched(self, task=None, exit_after=False):
        self.start_timeout = wait_settings.get(wait_settings.START_TIMEOUT)
        run = StartRun(self, task, exit_after)
        with _runs_lock:
            _runs[run.thread_ident] = run
        self._ok_bd2_start_run = run
        watchdog = threading.Thread(
            target=_watch, args=(run,), name="ok-bd2-start-watchdog", daemon=True
        )
        watchdog.start()
        try:
            return original(self, task, exit_after)
        finally:
            run.finished = True
            with _runs_lock:
                if _runs.get(run.thread_ident) is run:
                    del _runs[run.thread_ident]
            if run.cancelled:
                logger.info("启动：取消的那次启动已经停下")
            elif run.abandoned:
                logger.info("启动：卡住的那一步后来返回了")

    return do_start_watched


def _wrap_start_device(original):
    @wraps(original)
    def start_device_with_retries(self, initial_refresh_done=False):
        run = _run_here()
        if run is None:
            return original(self, initial_refresh_done)
        retries = wait_settings.get(wait_settings.START_RETRIES)
        attempt = 0
        while True:
            last = attempt >= retries
            run.hold_timeouts = not last
            run.held_timeout = None
            try:
                if attempt == 0:
                    result = original(self, initial_refresh_done)
                else:
                    result = _wait_again(self, original)
            except StartAbandoned:
                if not run.cancelled:
                    raise
                # 取消: ok would log it as an ERROR with a traceback, which
                # reads like a failure in the player's log (2K live 12-04).
                logger.info("启动：已取消，不再等游戏")
                return False
            finally:
                run.hold_timeouts = False
            if result or run.held_timeout is None or run.abandoned or self.exit_event.is_set():
                return result
            attempt += 1
            logger.info(f"启动：第 {attempt} 次再等一轮（最多 {retries} 次）")
            _real_communicate().starting_emulator.emit(False, None, int(self.start_timeout))

    return start_device_with_retries


def _wait_again(controller, original):
    """A retry: wait once more, opening the game again only if it is not running."""
    from src.utils.game_process import game_running

    if game_running() is False:
        logger.info("启动：游戏没在跑，重新打开")
        return original(controller, False)
    device = import_module("ok").og.device_manager.get_preferred_device()
    if device and device.get("device") == "windows":
        if not controller._wait_until_started_window_stable():
            return False
    if not controller._wait_until_device_ready():
        return False
    _real_communicate().starting_emulator.emit(True, None, 0)
    return True


class GameGone(Exception):
    """The game closed while 等游戏可以截图 waited for it."""


def _note_game_gone(run: StartRun, error) -> None:
    """Raise GameGone once the game has been gone GAME_GONE_SECONDS in this wait.

    Only while 等游戏可以截图 waits and the window is not connected; when it
    cannot tell whether the game runs, nothing changes.
    """
    if error is None or run.current_wait() != STEP_READY:
        run.game_gone_since = None
        return
    from src.utils.game_process import game_running

    if game_running() is not False:
        run.game_gone_since = None
        return
    now = monotonic()
    if run.game_gone_since is None:
        run.game_gone_since = now
        return
    if now - run.game_gone_since >= GAME_GONE_SECONDS:
        run.game_gone_since = None
        raise GameGone()


def _wrap_check_device_error(original):
    @wraps(original)
    def check_device_error_noted(self):
        error = original(self)
        run = _run_here()
        if run is not None:
            run.last_reason = str(error) if error else None
            _note_game_gone(run, error)
        return error

    return check_device_error_noted


def _wrap_wait_ready(original):
    """ok waits the whole 打开游戏最长等多久 even when the game is gone
    (live 2026-11-17: 180 s twice in a 桌面分身).  Once it is gone, this
    wait ends as a timeout, so the next round opens the game again at once."""

    @wraps(original)
    def wait_until_device_ready(self, *args, **kwargs):
        run = _run_here()
        if run is not None:
            run.game_gone = False
            run.game_gone_since = None
        try:
            return original(self, *args, **kwargs)
        except GameGone:
            if run is not None:
                run.game_gone = True
            logger.info(f"启动：游戏开了又关掉（{GAME_GONE_SECONDS:.0f} 秒没在跑），不再等这一轮")
            import_module("ok.core.start_controller").communicate.starting_emulator.emit(
                True, "Start game timeout!", 0
            )
            return False

    return wait_until_device_ready


# ------------------------------------------------------------------ watchdog


def _watch(run: StartRun) -> None:
    while not run.finished:
        if run.controller.exit_event.is_set() or run.abandoned:
            return
        stuck = run.stuck_step(monotonic())
        if stuck is not None:
            _give_up_waiting(run, *stuck)
            return
        threading.Event().wait(POLL_SECONDS)


# Threads whose stacks say nothing about a stuck start (idle Qt/pool waits).
QUIET_THREAD_WORDS = ("ok-bd2-start-watchdog",)
OTHER_STACK_LINES = 12


def other_threads_stacks(skip_ident: int | None, stacks: dict | None = None) -> str:
    """Where every other thread stands, short: a start that waits on a lock
    shows only the waiter, never who holds it (Leo's 4K 桌面分身 12-14
    23:48: 「找游戏视窗」 61 s in hdr_wgc.start_or_stop's ``with self.lock``,
    the task thread silent since 23:47:01, the holder unknown).

    Read with ``thread_stacks`` (faulthandler), never ``sys._current_frames()``:
    holding the UI thread's frame kept a paintEvent's QPainter alive and
    crashed the tool in Qt (YES-BD2 #131-#135)."""
    stacks = thread_stacks.stacks() if stacks is None else stacks
    names = {thread.ident: thread.name for thread in threading.enumerate()}
    parts = []
    for ident, lines in stacks.items():
        if ident == skip_ident or ident == threading.get_ident():
            continue
        name = names.get(ident, str(ident))
        if any(word in name for word in QUIET_THREAD_WORDS):
            continue
        parts.append(f"[{name}]\n" + "".join(f"  {line}\n" for line in lines[-OTHER_STACK_LINES:]))
    return "\n".join(parts)


def _give_up_waiting(run: StartRun, step: str, seconds: float) -> None:
    run.abandoned = True
    try:
        stacks = thread_stacks.stacks()
    except Exception as exc:  # only a log line; the give-up itself must go on
        logger.warning(f"启动卡住：读线程位置失败 {exc!r}")
        stacks = {}
    stack = "".join(f"  {line}\n" for line in stacks.get(run.thread_ident, []))
    logger.error(f"启动卡住：「{step}」{seconds:.0f} 秒没有结束，当时在：\n{stack}")
    others = other_threads_stacks(run.thread_ident, stacks)
    if others:
        logger.error(f"启动卡住时其他线程在：\n{others}")
    signal = _real_communicate().starting_emulator
    if step == STEP_EXECUTOR:
        state = STATE_EXECUTOR
    elif _game_ready():
        try:
            _start_without_waiting(run)
        except Exception as exc:
            logger.error("启动：直接开始失败", exc)
            state = STATE_EXECUTOR
        else:
            message = STUCK_TAKEN_OVER.format(step=step, seconds=round(seconds))
            logger.warning(message)
            signal.emit(True, None, 0)
            _real_communicate().notification.emit(
                message, "打开游戏", False, True, None, None, None
            )
            return
    else:
        state = STATE_NOT_CONNECTED
    message = STUCK_MESSAGE.format(step=step, seconds=round(seconds), state=state)
    logger.warning(message)
    signal.emit(True, message, 0)


def _game_ready() -> bool:
    """The game window is connected and gives a frame (looked at for at most 10 s)."""
    answer: list[bool] = []

    def look():
        try:
            device_manager = import_module("ok").og.device_manager
            capture = device_manager.capture_method
            answer.append(
                bool(
                    device_manager.device_connected()
                    and capture is not None
                    and capture.connected()
                    and capture.get_frame() is not None
                )
            )
        except Exception as exc:
            logger.info(f"启动：看不出游戏是否连上（{exc}）")
            answer.append(False)

    looker = threading.Thread(target=look, name="ok-bd2-start-ready", daemon=True)
    looker.start()
    looker.join(READY_CHECK_SECONDS)
    return bool(answer and answer[0])


def _start_without_waiting(run: StartRun) -> None:
    """What ok does after the game is ready: enable the tasks and start."""
    og = import_module("ok").og
    controller_class = type(run.controller)
    task = run.task
    if isinstance(task, int):
        task = og.executor.onetime_tasks[task]
    tasks = [t for t in og.executor.get_all_tasks() if getattr(t, "enable_after_start", False)]
    if task is not None and task not in tasks:
        tasks.append(task)
        if run.exit_after:
            task.exit_after_task = True
    for enable in tasks:
        controller_class._mark_task_enabled(enable)
    og.executor.start()


# ------------------------------------------------------------------ 取消


class _CancellableTime:
    """``time`` as ok's start_controller sees it.

    ok's two waits (等游戏视窗出现、等游戏可以截图) loop on ``time.sleep``
    until their timeout and only look at the app's exit; a start that was
    given up (取消, or the watchdog) ends at its next sleep instead of
    waiting out the rest of the 180 s.
    """

    def __init__(self, real):
        self._real = real

    def sleep(self, seconds):
        _raise_if_given_up()
        self._real.sleep(seconds)
        _raise_if_given_up()

    def __getattr__(self, name):
        return getattr(self._real, name)


def _raise_if_given_up() -> None:
    run = _run_here()
    if run is not None and run.abandoned:
        raise StartAbandoned("这次启动已经取消" if run.cancelled else "这次启动已经不等了")


def _ui(text: str) -> str:
    """The player's language (繁中 players get Traditional)."""
    try:
        from src.ui.traditional import ui_text

        return ui_text(text)
    except Exception:
        return text


def _start_controller():
    try:
        return import_module("ok").og.app.start_controller
    except Exception:
        return None


def cancel_start(controller=None) -> bool:
    """取消 on the start dialog: stop this start; True when one was running.

    The dialog closes either way, so a dialog left over from anything is
    never in the player's way.
    """
    controller = controller if controller is not None else _start_controller()
    run = getattr(controller, "_ok_bd2_start_run", None)
    running = run is not None and not run.finished and not run.abandoned
    step = None
    if running:
        with run.lock:
            step = run.steps[-1][0] if run.steps else None
        run.cancelled = True
        run.abandoned = True
    logger.warning(f"启动：玩家按了取消（{'在「' + step + '」' if step else '没有在等哪一步'}）")
    _cancel_waiting_runs()
    signals = _real_communicate()
    signals.starting_emulator.emit(True, None, 0)
    signals.notification.emit(
        _ui(CANCELLED_MESSAGE), _ui(CANCELLED_TITLE), False, False, None, None, None
    )
    return running


def _cancel_waiting_runs() -> None:
    """一键日常/周常 waiting for this game to open and log in is cancelled
    too: it would otherwise start the moment the game is opened by hand."""
    try:
        from src.ui.shell import actions

        if actions.cancel_login_wait():
            logger.info("启动：等登录的那次执行也取消了")
    except Exception as exc:
        logger.error("启动：取消等登录的执行失败", exc)


def start_in_progress(controller=None) -> bool:
    """Some start is opening the game; True when it cannot tell."""
    controller = controller if controller is not None else _start_controller()
    if controller is None:
        return True
    with _runs_lock:
        if any(not run.finished and not run.abandoned for run in _runs.values()):
            return True
    if not getattr(controller, "starting", False):
        return False
    # ok's flag stays up while a given-up start is still inside its stuck
    # step; that start shows nothing any more.
    last = getattr(controller, "_ok_bd2_start_run", None)
    return not (last is not None and last.abandoned and not last.finished)


def _add_cancel_button(window) -> None:
    """Give ok's start dialog a 取消 and a check that it is still needed."""
    dialog = getattr(window, "emulator_starting_dialog", None)
    if dialog is None or getattr(dialog, "_ok_bd2_cancel", None) is not None:
        return
    from PySide6.QtCore import QTimer
    from qfluentwidgets import PushButton

    button = PushButton(_ui(CANCEL_BUTTON), dialog.widget)
    button.clicked.connect(lambda: cancel_start())
    layout = dialog.widget.layout()
    if layout is not None:
        # spinner, label, then 取消 (before the closing stretch)
        layout.insertSpacing(max(0, layout.count() - 1), 16)
        layout.insertWidget(max(0, layout.count() - 1), button)
    dialog._ok_bd2_cancel = button
    dialog._ok_bd2_idle_checks = 0
    timer = QTimer(dialog)
    timer.setInterval(STALE_CHECK_MS)
    timer.timeout.connect(lambda: _close_if_stale(dialog))
    timer.start()
    dialog._ok_bd2_stale_timer = timer


def _close_if_stale(dialog) -> None:
    try:
        if not dialog.isVisible() or start_in_progress():
            dialog._ok_bd2_idle_checks = 0
            dialog._ok_bd2_stale_closed = False
            return
        dialog._ok_bd2_idle_checks += 1
        if dialog._ok_bd2_idle_checks < STALE_CHECKS:
            return
        dialog._ok_bd2_idle_checks = 0
        if getattr(dialog, "_ok_bd2_stale_closed", False):
            # The fade-out of the last close never ended: hide it outright.
            logger.warning("启动：等待窗关了还在，直接藏起来")
            dialog.hide()
            return
        dialog._ok_bd2_stale_closed = True
        logger.warning("启动：等待窗还开着，但已经没有在打开游戏，关掉等待窗")
        dialog.close()
    except Exception as exc:
        logger.error("启动：检查等待窗失败", exc)


# ------------------------------------------------------------------ install


def _wrap_start(original):
    @wraps(original)
    def start_not_behind_stuck(self, task=None, exit_after=False):
        run = getattr(self, "_ok_bd2_start_run", None)
        if run is not None and run.abandoned and not run.finished:
            # The handler thread is still inside the stuck step: a new press
            # would wait behind it forever.
            logger.info("启动：上一次启动还卡着，这次另外开始")
            self.starting = True
            threading.Thread(
                target=self.do_start, args=(task, exit_after), name="ok-bd2-start", daemon=True
            ).start()
            return
        return original(self, task, exit_after)

    return start_not_behind_stuck


def _guard_dialog(original):
    @wraps(original)
    def starting_emulator_guarded(self, done, error, seconds_left):
        try:
            result = original(self, done, error, seconds_left)
            if not done:
                try:
                    _add_cancel_button(self)
                except Exception as exc:
                    logger.error("启动等待窗加不上取消", exc)
            return result
        except Exception as exc:
            logger.error("启动等待窗更新失败", exc)
            if done:
                dialog = getattr(self, "emulator_starting_dialog", None)
                if dialog is not None:
                    try:
                        dialog.close()
                    except Exception as close_exc:
                        logger.error("启动等待窗关不掉", close_exc)
            if error:
                try:
                    from ok.core.notifications import alert_error

                    alert_error(error, True)
                except Exception as alert_exc:
                    logger.error("启动错误没能显示", alert_exc)

    return starting_emulator_guarded


def install_start_watchdog() -> None:
    start_controller = import_module("ok.core.start_controller")
    controller = start_controller.StartController
    if getattr(controller, _MARKER, False):
        return
    setattr(controller, _MARKER, True)

    start_controller.communicate = _StartSignals(start_controller.communicate)
    start_controller.time = _CancellableTime(start_controller.time)
    start_controller.execute = _step(STEP_LAUNCH, start_controller.execute)

    controller.start = _wrap_start(controller.start)
    controller.do_start = _wrap_do_start(controller.do_start)
    controller.start_device = _wrap_start_device(controller.start_device)
    controller._wait_until_started_window_stable = _step(
        STEP_WINDOW, controller._wait_until_started_window_stable
    )
    controller._wait_until_device_ready = _step(
        STEP_READY, _wrap_wait_ready(controller._wait_until_device_ready)
    )
    controller.check_device_error = _step(
        STEP_CHECK, _wrap_check_device_error(controller.check_device_error)
    )
    controller.check_resolution = _step(STEP_RESIZE, controller.check_resolution)
    controller.try_capture_a_frame = staticmethod(
        _step(STEP_CAPTURE, controller.try_capture_a_frame)
    )
    controller.check_gpu_driver_post_processing = _step(
        STEP_GPU, controller.check_gpu_driver_post_processing
    )

    device_manager = import_module("ok.device.DeviceManager").DeviceManager
    device_manager.do_refresh = _step(STEP_REFRESH, device_manager.do_refresh)
    executor = import_module("ok.task.TaskExecutor").TaskExecutor
    executor.start = _step(STEP_EXECUTOR, executor.start)

    try:
        main_window = import_module("ok.ui.qt.MainWindow").MainWindow
    except Exception as exc:  # no Qt (tests without a display)
        logger.info(f"start watchdog: main window not guarded ({exc})")
    else:
        main_window.starting_emulator = _guard_dialog(main_window.starting_emulator)
