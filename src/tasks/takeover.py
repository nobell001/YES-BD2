"""Stop the running task as soon as the user takes over the game.

The tool clicks by posting messages to the game window, so the real mouse and
keyboard belong to the user.  A real click, wheel turn or key press on the
game while a one-time task runs means the user took over (users do this
within seconds of anything looking stuck): the task is stopped the way the
Stop button does it, so the tool never fights the user for the game.

Ignored:
- our own real input (sale-list drags, WASD walking): Windows flags it as
  injected;
- anything in other windows: the tool is meant to run in the background;
- a click that only brings the game to the front (it was behind another
  window when pressed);
- mouse movement alone, F1-F24 (ok's Start/Stop hotkey is F9) and PrintScreen;
  Alt+F4 does count: it closes the game, the run is not to reopen it;
- keys with Alt or Win held (Alt+Tab, Win+D...): switching windows;
- anything on the 桌面分身 (input reaches the clone only by accident);
- a press on the in-game status bar's buttons (src/utils/game_status_bar);
- the player's mouse while the tool moves the real cursor: held here, kept
  off the game, a press on a bar button pressed for it (src/utils/mouse_guard);
- any input while the running task says the player plays along
  (``player_plays_along``, e.g. recording a 魔兽追踪者 fight);
- a press on the game window's title bar or border: moving or sizing the
  window is not playing (Leo 2026-12-04 「拖動視窗應該沒關係吧」);
- the player's keys while a press borrows the front from their window for a
  moment (Leo 2026-12-04 「只改遊戲外」): kept off the game, they were typing
  into their own window (src/utils/mouse_guard ``borrowing``).

Every real mouse event also tells mouse_guard when the player last used the
mouse: the tool's presses wait until it stood still (mouse_guard.mouse_quiet).

A paused run is not stopped (decision 8 of the 10-10 plan, its default: 暂停 is there so the player
can step in); it is marked ``player_stepped_in`` and, after 继续, looks at
the screen again before its next press (BaseBD2Task.sleep).
"""

from __future__ import annotations

import sys
import threading

from ok import Logger

logger = Logger.get_logger(__name__)

WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
MOUSE_PRESS_MESSAGES = frozenset(
    {
        0x0201,  # WM_LBUTTONDOWN
        0x0204,  # WM_RBUTTONDOWN
        0x0207,  # WM_MBUTTONDOWN
        0x020A,  # WM_MOUSEWHEEL
        0x020B,  # WM_XBUTTONDOWN
        0x020E,  # WM_MOUSEHWHEEL
    }
)
# The button up that follows each down, for a press kept off the game.
BUTTON_UP = {0x0201: 0x0202, 0x0204: 0x0205, 0x0207: 0x0208, 0x020B: 0x020C}
LLMHF_INJECTED = 0x01
LLKHF_INJECTED = 0x10
# tools/sim_player.py marks its SendInput events with this dwExtraInfo: they
# count as the player's own, so a live test can stand in for a person using
# another window (Leo 2026-12-04 「模擬一下假設有別的視窗一直點滑鼠 點鍵盤」).
SIMULATED_PLAYER = 0x42443250  # "BD2P"


def _flags(data, injected: int) -> int:
    """The event's flags, with a simulated player's input counted as real."""
    flags = int(getattr(data, "flags", 0) or 0)
    try:
        if int(getattr(data, "dwExtraInfo", 0) or 0) == SIMULATED_PLAYER:
            return flags & ~injected
    except (TypeError, ValueError):
        pass
    return flags
LLKHF_ALTDOWN = 0x20
FUNCTION_KEYS = range(0x70, 0x88)  # VK_F1 .. VK_F24
VK_F4 = 0x73
# Lock and modifier keys alone never operate the game.  On the 桌面分身,
# Remote Desktop re-sends their state as real key presses whenever its window
# gains or loses focus (live 2026-10-03: 公会、小屋、酒馆 stopped as 「键盘」
# while nobody typed into the clone).
STATE_KEYS = frozenset(
    {
        0x10, 0x11, 0x12,  # Shift, Ctrl, Alt
        0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,  # left/right Shift, Ctrl, Alt
        0x5B, 0x5C,  # Windows keys
        0x14, 0x90, 0x91,  # Caps Lock, Num Lock, Scroll Lock
        0x15, 0x19,  # IME Kana/Hangul, Kanji
    }
)  # fmt: skip
# Taking a screenshot never operates the game (live 2026-10-07: Leo's
# PrintScreen for a bug report stopped 一键完成日常 on the 桌面分身).
IGNORED_KEYS = STATE_KEYS | {0x2C}  # VK_SNAPSHOT


def mouse_takeover(msg: int, flags: int, window_is_game: bool, game_in_front: bool) -> bool:
    """A real press or wheel on the game window while it already had focus."""
    return (
        msg in MOUSE_PRESS_MESSAGES
        and not flags & LLMHF_INJECTED
        and window_is_game
        and game_in_front
    )


def key_takeover(msg: int, flags: int, vk: int, game_in_front: bool, win_down: bool = False) -> bool:
    """A real key press while the game has the keyboard (F-keys and state keys excepted)."""
    # The player closing the game is no 闪退 to reopen (decision 9 of the 10-10 plan, its default).
    closes_game = vk == VK_F4 and bool(flags & LLKHF_ALTDOWN)
    # Alt+Tab, Alt+Esc, Win+D, Win+Tab...: switching windows, not playing
    # (Leo 2026-12-04 「或是按了alt tab這類的」).  The game takes no Alt or Win
    # shortcut; Alt+F4 still counts above.
    switches_window = (bool(flags & LLKHF_ALTDOWN) or win_down) and not closes_game
    return (
        msg in (WM_KEYDOWN, WM_SYSKEYDOWN)
        and not flags & LLKHF_INJECTED
        and not switches_window
        and (closes_game or (vk not in FUNCTION_KEYS and vk not in IGNORED_KEYS))
        and game_in_front
    )


def _win_key_down() -> bool:
    try:
        import win32api

        return any(int(win32api.GetAsyncKeyState(vk)) & 0x8000 for vk in (0x5B, 0x5C))
    except Exception:
        return False


def game_window_handles(executor) -> set[int]:
    interaction = getattr(executor, "interaction", None)
    window = getattr(interaction, "hwnd_window", None)
    handles = {getattr(window, "hwnd", None), getattr(window, "top_hwnd", None)}
    handles.update(info[0] for info in (getattr(window, "hwnds", None) or []) if info)
    return {handle for handle in handles if handle}


class TakeoverMonitor:
    """Low-level input listener, started once the first task runs."""

    def __init__(self, executor):
        self.executor = executor
        self._stopped_task = None
        self._listeners = []
        self._hook_errors = set()
        self._swallow_up: set[int] = set()  # ups of downs kept off the game
        self._passed_down: set[int] = set()  # ups still owed for downs let through
        try:
            from src.utils.clone_desktop import in_clone

            self.in_clone = in_clone()
        except Exception:
            self.in_clone = False

    # -- decisions (run inside the hook: keep them fast) -----------------------

    def _running_task(self):
        task = getattr(self.executor, "current_task", None)
        if task is None or task not in (getattr(self.executor, "onetime_tasks", None) or []):
            return None  # idle, or a trigger such as auto-login
        if task is self._stopped_task:
            return None
        if getattr(task, "player_plays_along", False):
            return None  # e.g. recording a fight: the player's clicks are expected
        return task

    def _root_is_game(self, hwnd) -> bool:
        import win32gui

        handles = game_window_handles(self.executor)
        if not hwnd or not handles:
            return False
        try:
            root = win32gui.GetAncestor(hwnd, 2)  # GA_ROOT
        except Exception:
            return False
        return hwnd in handles or root in handles

    def _on_client(self, hwnd, point) -> bool:
        """``point`` is inside the game's picture, not on its title bar or
        border (True when that cannot be told: the old rule)."""
        import win32gui

        try:
            root = win32gui.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT
            left, top, right, bottom = win32gui.GetClientRect(root)
            x0, y0 = win32gui.ClientToScreen(root, (left, top))
            x1, y1 = win32gui.ClientToScreen(root, (right, bottom))
        except Exception:
            return True
        return x0 <= point[0] < x1 and y0 <= point[1] < y1

    def on_mouse(self, msg, data) -> bool:
        try:
            if not self.in_clone and not _flags(data, LLMHF_INJECTED) & LLMHF_INJECTED:
                from src.utils import mouse_guard

                mouse_guard.note_player_mouse()
        except Exception as exc:
            self._note_hook_error("鼠标", exc)
        try:
            keep_off = self._keep_off_game(msg, data)
        except Exception as exc:
            self._note_hook_error("鼠标", exc)
            keep_off = False
        if not keep_off and msg in BUTTON_UP and not _flags(data, LLMHF_INJECTED) & LLMHF_INJECTED:
            self._passed_down.add(BUTTON_UP[msg])
            self._swallow_up.discard(BUTTON_UP[msg])  # one whose up never came
        if keep_off:
            self._suppress_mouse()  # raises: the event goes nowhere
            return False
        if self.in_clone:
            # Input reaches the 桌面分身 only through its viewer window, mostly
            # by accident: a click to focus the viewer (the game is always in
            # front inside the clone), or typing and screenshots meant for the
            # own desktop (live 2026-10-07: Right arrow, PrintScreen; 10-03 a
            # click).  The run there is stopped with the tool's stop button.
            return False
        try:
            if msg in MOUSE_PRESS_MESSAGES and not _flags(data, LLMHF_INJECTED) & LLMHF_INJECTED:
                task = self._running_task()
                if task is not None:
                    import win32gui

                    from src.utils import game_status_bar

                    point = (data.pt.x, data.pt.y)
                    logger.info(f"takeover: a real press at {point}")
                    if game_status_bar.on_button(point):
                        # Aimed at the status bar's button, even when the press
                        # beat the button waking up (Leo's 4K 2026-10-28 16:02).
                        logger.info("takeover: a press on the status bar's button, not the game")
                        return False
                    # A click on the in-game status bar goes through to the game.
                    hwnd = game_status_bar.window_at(point)
                    # The hook runs before the click is handled, so the
                    # foreground is still the window that had focus.
                    front = self._root_is_game(win32gui.GetForegroundWindow())
                    # While paused, the click that brings the game forward
                    # may have changed its screen too.
                    front = front or bool(getattr(task, "paused", False))
                    on_game = self._root_is_game(hwnd)
                    if on_game and not self._on_client(hwnd, point):
                        logger.info("takeover: a press on the game window's title bar or border, not the game")
                        on_game = False
                    if mouse_takeover(msg, _flags(data, LLMHF_INJECTED), on_game, front):
                        self._take_over(task, "鼠标")
        except Exception as exc:
            self._note_hook_error("鼠标", exc)
        return False  # never hand the event to pynput callbacks (none are set)

    def _keep_off_game(self, msg, data) -> bool:
        """The player's mouse event never reaches the game: while the tool
        moves the real cursor (src/utils/mouse_guard), or a press on a
        status bar button that is not taking clicks yet.  A press on a bar
        button is that button's press (Leo's 4K 2026-10-28 16:29
        「按好幾次才有反應」)."""
        if self.in_clone or _flags(data, LLMHF_INJECTED) & LLMHF_INJECTED:
            return False
        from src.utils import game_status_bar, mouse_guard

        if msg in self._swallow_up:
            self._swallow_up.discard(msg)
            return True
        if msg in self._passed_down:
            # Windows saw this button go down: without its up the button stays
            # held for every program (title bars and other windows take no
            # click until Ctrl+Alt+Del, the look of YES-BD2 #173).
            self._passed_down.discard(msg)
            return False
        if mouse_guard.active():
            if msg in BUTTON_UP:
                self._swallow_up.add(BUTTON_UP[msg])
                action = game_status_bar.button_at(mouse_guard.player_point())
                if action is not None and msg == 0x0201:
                    logger.info(f"takeover: {action} pressed on the status bar (tool on the mouse)")
                    game_status_bar.press(action)  # 不用确认：点的是工具自己的状态栏，不是游戏
                else:
                    logger.info("takeover: a press while the tool is on the mouse, kept off")
            return True
        if msg == 0x0201 and self._running_task() is not None:
            point = (data.pt.x, data.pt.y)
            action = game_status_bar.button_at(point)
            if action is not None and not game_status_bar.live_at(point):
                # The press beat the button waking up: it would go through to the game.
                logger.info(f"takeover: {action} pressed on the status bar before it took clicks")
                self._swallow_up.add(BUTTON_UP[msg])
                game_status_bar.press(action)  # 不用确认：点的是工具自己的状态栏，不是游戏
                return True
        return False

    def _suppress_mouse(self) -> None:
        listener = self._listeners[0] if self._listeners else None
        suppress = getattr(listener, "suppress_event", None)
        if callable(suppress):
            suppress()

    def _suppress_key(self) -> None:
        listener = self._listeners[1] if len(self._listeners) > 1 else None
        suppress = getattr(listener, "suppress_event", None)
        if callable(suppress):
            suppress()

    def on_key(self, msg, data) -> bool:
        if self.in_clone:
            return False
        keep_off = False
        try:
            if msg in (WM_KEYDOWN, WM_SYSKEYDOWN) and not _flags(data, LLKHF_INJECTED) & LLKHF_INJECTED:
                task = self._running_task()
                if task is not None:
                    import win32gui

                    from src.utils import mouse_guard

                    front = self._root_is_game(win32gui.GetForegroundWindow())
                    if key_takeover(msg, _flags(data, LLKHF_INJECTED), data.vkCode, front, _win_key_down()):
                        if mouse_guard.borrowing() and not getattr(task, "paused", False):
                            # The game is in front only for the tool's press:
                            # the player was typing into their own window.
                            logger.info(f"takeover: key vk=0x{data.vkCode:02X} while a press borrows the front, kept off")
                            keep_off = True
                        else:
                            if not getattr(task, "paused", False):
                                logger.info(f"takeover: real key vk=0x{data.vkCode:02X} on the game")
                            self._take_over(task, "键盘")
        except Exception as exc:
            self._note_hook_error("键盘", exc)
        if keep_off:
            self._suppress_key()  # raises: the key goes nowhere
        return False

    def _note_hook_error(self, source: str, exc: Exception) -> None:
        # Once per kind of error and run: the hook sees every mouse move.
        # Never raise from here: an error leaving the hook ends the listener.
        try:
            key = (source, type(exc).__name__)
            if key not in self._hook_errors:
                self._hook_errors.add(key)
                logger.warning(f"takeover: {source}检测出错，玩家接手可能认不出：{exc!r}")
        except Exception:
            pass

    def _take_over(self, task, source: str) -> None:
        if getattr(task, "paused", False):
            # Paused for the player to step in: no stop, a look after 继续.
            if not getattr(task, "player_stepped_in", False):
                logger.info(f"takeover: the player used the paused game ({source})")
            task.player_stepped_in = True
            return
        self._stopped_task = task
        # Off the hook thread: Windows drops a hook that answers slowly.
        threading.Thread(target=self._stop, args=(task, source), daemon=True).start()

    def _stop(self, task, source: str) -> None:
        if getattr(self.executor, "current_task", None) is not task:
            return
        self.executor.stop_current_task()
        try:
            task.log_warning(
                f"检测到你在操作游戏（{source}），已自动停止「{task.name}」。"
                "需要继续时重新点开始即可。",
                notify=True,
            )
        except Exception:
            logger.warning(f"takeover: stopped {task.name} ({source})")

    def on_task(self, task) -> None:
        # Emitted when a one-time task starts (running) and when it ends; a
        # start, even of the task stopped last time, is watched again.
        if getattr(task, "running", False):
            self._stopped_task = None
            self._hook_errors.clear()

    # -- lifecycle ---------------------------------------------------------------

    def start(self) -> bool:
        try:
            from pynput import keyboard, mouse
        except Exception as exc:  # pragma: no cover - missing optional backend
            logger.warning(f"takeover monitor unavailable: {exc}")
            return False
        self._listeners = [
            mouse.Listener(win32_event_filter=self.on_mouse),
            keyboard.Listener(win32_event_filter=self.on_key),
        ]
        for listener in self._listeners:
            listener.daemon = True
            listener.start()
        if not self.in_clone:
            # The tool's taps and drags hold only the mouse from now on.
            from src.utils import mouse_guard

            mouse_guard.set_hooked(True)
        logger.info("takeover monitor started")
        return True


def install_takeover_monitor() -> bool:
    """Start watching for a user takeover when the first task runs."""
    if sys.platform != "win32" or getattr(install_takeover_monitor, "_installed", False):
        return False
    from ok.core.events import communicate

    install_takeover_monitor._installed = True
    state = {"monitor": None}

    def on_task(task):
        monitor = state["monitor"]
        if monitor is None:
            if not getattr(task, "running", False):
                return
            from ok import og

            executor = getattr(og, "executor", None)
            if executor is None:
                return
            monitor = TakeoverMonitor(executor)
            if not monitor.start():
                return
            state["monitor"] = monitor
        monitor.on_task(task)

    communicate.task.connect(on_task)
    install_takeover_monitor._state = state
    install_takeover_monitor._on_task = on_task
    return True
