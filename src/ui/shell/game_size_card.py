"""游戏视窗大小: pick a size, and every newly opened game window gets it."""

from __future__ import annotations

import time

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QWidget

from src.ui.shell.safe import guarded
from src.ui.shell.widgets import Button, Segmented, hbox, tf

# How long a 「调整」 result stays before the live window size shows again.
MESSAGE_SECONDS = 8.0
GAME_SIZES = {(1920, 1080): "1080p", (2560, 1440): "2K", (3840, 2160): "4K"}


class GameSizeCard(QWidget):
    """Resize the game window to a common size: the control of a row in 设置
    since 2026-12-22 (its watch works from the start of the tool).  What the
    window is now, or came to, goes out as ``said`` for the line under the
    row's name.

    Gives ``ManualResolutionController`` the three things it drives:
    ``apply_button``, ``selected_resolution`` and ``set_status``.
    """

    said = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        from src.ui.manual_resolution import (
            DEFAULT_MANUAL_RESOLUTION,
            MANUAL_RESOLUTIONS,
            ManualResolutionController,
            format_resolution,
        )

        self._format = format_resolution
        # Only the three sizes the tool is built and tested for (Leo, 2026-10-03).
        self._sizes = tuple(size for size in GAME_SIZES if size in MANUAL_RESOLUTIONS)
        row = hbox(self, (0, 0, 0, 0), 8)
        self.words = ""
        from src.utils import game_size

        self._saved = game_size.saved_size()
        start = self._saved if self._saved in self._sizes else DEFAULT_MANUAL_RESOLUTION
        self.choice = Segmented(
            [GAME_SIZES[size] for size in self._sizes],
            GAME_SIZES[start],
            hints={GAME_SIZES[size]: format_resolution(size) for size in self._sizes},
        )
        row.addWidget(self.choice)
        self.apply_button = Button("调整", "secondary", size="sm")
        row.addWidget(self.apply_button)
        self.controller = ManualResolutionController(self)
        self.apply_button.clicked.connect(self.controller.apply_selected_resolution)
        self.choice.changed.connect(self._picked)
        self._message = ""
        self._message_at = 0.0
        # Until someone picks a size, the list follows the game window; a
        # saved size is the player's pick (2026-12-04 「自选分辨率…记忆」).
        self._user_picked = self._saved is not None
        # Each newly opened game window is set to the saved size once.  Its
        # own timer: the 首页 only refreshes while it is shown and idle.
        self._watch = game_size.SavedSizeWatch()
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(1000)
        self._watch_timer.timeout.connect(
            guarded("game size watch", self._watch_tick, self._watch_timer.stop)
        )
        self._watch_timer.start()
        self.apply_button.clicked.connect(self._pressed)

    @property
    def selected_resolution(self) -> tuple[int, int]:
        value = self.choice.value()
        return next(size for size in self._sizes if GAME_SIZES[size] == value)

    def _say(self, text: str) -> None:
        self.words = text
        self.said.emit(text)

    def _picked(self, _name: str) -> None:
        self._user_picked = True

    def _pressed(self) -> None:
        # A size set by hand is this window's: the watch leaves it alone.
        self._watch.done(self._live_hwnd())

    def remember_resolution(self, size: tuple[int, int]) -> None:
        """「调整」 worked: keep the size for next time (the controller calls this)."""
        from src.utils import game_size

        size = (int(size[0]), int(size[1]))
        if size not in self._sizes:
            return
        game_size.remember_size(size)
        self._saved = size
        self._user_picked = True
        self._watch.done(self._live_hwnd())

    def _live_hwnd(self) -> int:
        from ok import og

        window = getattr(getattr(og, "device_manager", None), "hwnd_window", None)
        if window is None or not getattr(window, "exists", False):
            return 0
        return int(getattr(window, "hwnd", 0) or 0)

    def _idle(self) -> bool:
        from ok import og

        executor = getattr(og, "executor", None)
        if getattr(executor, "current_task", None) is not None:
            return False
        try:
            from src.utils.clone_desktop import in_clone

            # The tool inside a 桌面分身 leaves the clone's game as it is.
            return not in_clone()
        except Exception:
            return True

    def _watch_tick(self) -> None:
        if self.isVisible():
            self.refresh()
        if self.controller.busy:
            return
        hwnd = self._live_hwnd()
        due = self._watch.due(
            hwnd,
            self._live_size(),
            self._saved,
            self._idle(),
            time.monotonic(),
            fullscreen=self._fullscreen(hwnd),
        )
        if due:
            self._watch.done(hwnd)
            self.controller.apply_saved_resolution(self._saved)

    def _fullscreen(self, hwnd: int) -> bool:
        if not hwnd or self._saved is None:
            return False
        from src.ui.manual_resolution import covers_monitor

        return covers_monitor(hwnd)

    def set_status(self, status: str) -> None:
        self._message = status
        self._message_at = time.monotonic()
        self._say(status)

    def _live_size(self) -> tuple[int, int] | None:
        """The game window's size right now, as the sidebar shows it."""
        from ok import og

        window = getattr(getattr(og, "device_manager", None), "hwnd_window", None)
        width = int(getattr(window, "width", 0) or 0)
        height = int(getattr(window, "height", 0) or 0)
        if window is not None and getattr(window, "exists", False) and width and height:
            return width, height
        return None

    def refresh(self) -> None:
        # A result from 「调整」 stays a few seconds, then the live size takes
        # over: the window can change size later (Leo 2026-10-03 saw an old
        # "1920 × 1080" result next to a 4K window).
        if self._message:
            if self.controller.busy or time.monotonic() - self._message_at < MESSAGE_SECONDS:
                return
            self._message = ""
        size = self._live_size()
        if size is None:
            self._say("")
            return
        if self._saved is not None:
            self._say(
                tf(
                    "现在 {size} · 游戏打开时自动调成 {saved}",
                    size=self._format(size),
                    saved=self._format(self._saved),
                )
            )
        else:
            self._say(tf("现在 {size}，选好大小按「调整」", size=self._format(size)))
        if not self._user_picked and size in self._sizes:
            self.choice.set_value(GAME_SIZES[size])
