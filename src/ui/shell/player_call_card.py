"""「需要你」 card: a run waits for the player (player 2026-12-03).

「在桌面分身或原桌面需求玩家介入时加入提示音，并且通过Windows或其他方式弹窗提醒」

A call (src/utils/player_call.py) plays a short sound and shows this small
card in the corner of the screen, over everything, without taking the
keyboard from the window in front.  It stays until 知道了, or closes by
itself once the run goes on (the player did the step, pressed 继续, the
screen moved again) or ended.  A Windows toast alone was easy to miss:
Windows holds toasts back while a game fills the screen.

Leo 2026-12-03 「卡片一樣要可以隱藏 然後設定裡可以開回來」: 「不再跳出」 on the
card turns it off (the sound stays); the 推剧情 page turns it back on, and
sets the sound's volume with a 试听 (「讓用戶試聽 調音量」).

The tool in the 桌面分身 never shows it: there the call goes out with the
clone's notices and the tool outside shows it (clone_flow.relay_notices).
"""

from __future__ import annotations

import time

import shiboken6
from ok.util.logger import Logger
from PySide6.QtCore import QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget

from src.ui.shell import data, theme
from src.ui.shell.floating import Panel
from src.ui.shell.fps_notice import WarnIcon
from src.ui.shell.safe import guarded
from src.ui.shell.widgets import Button, Text, hbox, t, vbox
from src.utils import clone_desktop, player_call

logger = Logger.get_logger(__name__)

CARD_WIDTH = 380  # without the shadow
EDGE = 16  # from the screen's corner (above the taskbar)
CHECK_MS = 1000
SETTLE_S = 5.0  # a call comes a moment before the run marks the wait
SOUND_GAP_S = 10.0  # calls closer together than this ring once
CLONE_FRESH_S = 15.0


class CallCard(QWidget):
    PAD = (20, 16)

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet(theme.style_sheet())
        self.panel = Panel(self)
        pad = Panel.SHADOW
        side, top = self.PAD
        column = vbox(self.panel, (pad + side, pad - 6 + top, pad + side, pad + 6 + top), 10)
        head = hbox(None, (0, 0, 0, 0), 12)
        head.addWidget(WarnIcon(36), 0, Qt.AlignVCenter)
        words = vbox(None, (0, 0, 0, 0), 4)
        self.title = Text("", "h3")
        words.addWidget(self.title)
        self.body = Text("", "sub", wrap=True)
        words.addWidget(self.body)
        head.addLayout(words, 1)
        column.addLayout(head)
        row = hbox(None, (0, 0, 0, 0), 8)
        self.hide_button = Button("不再跳出", "flat", "eye-off", on_click=self.turn_off)
        self.hide_button.setToolTip(t("推剧情页「需要你时」可以再打开"))
        row.addWidget(self.hide_button)
        row.addStretch(1)
        self.ok_button = Button("知道了", "primary", on_click=self.dismiss)
        row.addWidget(self.ok_button)
        column.addLayout(row)
        self.dismissed = False
        self._kept_out = False

    def set_call(self, title: str, message: str) -> None:
        self.setStyleSheet(theme.style_sheet())  # 淡紫 / 深色 as it is now
        self.title.set_text(title)
        self.body.set_text(message)
        self.dismissed = False
        self._fit()

    def _fit(self) -> None:
        width = CARD_WIDTH + 2 * Panel.SHADOW
        layout = self.panel.layout()
        layout.invalidate()
        layout.activate()
        height = max(layout.totalSizeHint().height(), layout.totalHeightForWidth(width) if layout.hasHeightForWidth() else 0)
        self.panel.setFixedSize(width, height)
        self.setFixedSize(width, height)
        area = _screen_area()
        if area is not None:
            self.move(area.right() - width - EDGE + Panel.SHADOW, area.bottom() - height - EDGE + Panel.SHADOW)

    def show_card(self) -> None:
        self.show()
        self.raise_()
        if not self._kept_out:
            self._kept_out = keep_out_of_pictures(int(self.winId()))

    def dismiss(self) -> None:
        self.dismissed = True
        self.hide()

    def turn_off(self) -> None:
        """「卡片可以隱藏」: no more cards until the 推剧情 page turns them on."""
        player_call.set_card_on(False)
        self.dismiss()


def _screen_area() -> QRect | None:
    """The corner of the screen the game is on (the primary one otherwise)."""
    screen = None
    try:
        from src.ui.shell import game_status

        for hwnd in game_status.game_handles():
            area = game_status.game_area(hwnd)
            if area is not None:
                screen = QGuiApplication.screenAt(area.center())
                if screen is not None:
                    break
    except Exception:
        screen = None
    screen = screen or QGuiApplication.primaryScreen()
    return screen.availableGeometry() if screen is not None else None


def keep_out_of_pictures(hwnd: int) -> bool:
    """The card sits over the game: keep it out of the run's screenshots."""
    import sys

    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11))  # WDA_EXCLUDEFROMCAPTURE
    except Exception:
        return False


# ------------------------------------------------------------ the calls


def local_wait_over() -> bool:
    """The run here no longer waits for the player (or ended)."""
    task = data.current_task()
    if task is None:
        return True
    return not getattr(task, "paused", False) and not getattr(task, "waiting_for_player", False)


def clone_wait_over() -> bool:
    """The run in the 桌面分身 no longer waits for the player (or ended)."""
    status = clone_desktop.read_status(CLONE_FRESH_S)
    if not status or not status.get("running"):
        return True
    return not status.get("paused") and not status.get("waiting")


class Calls(QObject):
    """Shows each call: sound + card; closes the card when the wait is over.

    A run calls from its own thread: the card is made and shown on the
    window's thread (``_called`` is queued there)."""

    _called = Signal(str)

    def __init__(self, parent=None, make_card=CallCard, sound=player_call.play_sound, clock=time.monotonic):
        super().__init__(parent)
        self._called.connect(self._call_here)
        self._make_card = make_card
        self._sound = sound
        self._clock = clock
        self.card = None
        self.from_clone = False
        self.shown_at = 0.0
        self.rang_at = None
        self._timer = None
        if parent is not None:
            self._timer = QTimer(self)
            self._timer.timeout.connect(guarded("player call card", self.tick))
            self._timer.start(CHECK_MS)

    def call(self, message: str, from_clone: bool = False) -> None:
        now = self._clock()
        title = t(player_call.CALL_TITLE)
        if from_clone:
            title = f"{t('桌面分身')} · {title}"
        logger.info(f"player call ({'clone' if from_clone else 'here'}): {message}")
        if self.rang_at is None or now - self.rang_at >= SOUND_GAP_S:
            self.rang_at = now
            self._sound()
        if not player_call.card_on():
            return  # 「不再跳出」: the toast and the sound only
        if self.card is None or not shiboken6.isValid(self.card):
            self.card = self._make_card()
        self.from_clone = from_clone
        self.shown_at = now
        self.card.set_call(title, message)
        self.card.show_card()

    def tick(self) -> None:
        card = self.card
        if card is None or not card.isVisible():
            return
        if self._clock() - self.shown_at < SETTLE_S:
            return
        if clone_wait_over() if self.from_clone else local_wait_over():
            card.hide()

    def on_notification(self, message, title=None, _error=False, tray=False, *_rest) -> None:
        """A run here called (ok's communicate.notification, any thread)."""
        if not tray or not player_call.is_call(title) or clone_desktop.in_clone():
            return
        self._called.emit(str(message or ""))

    def _call_here(self, message: str) -> None:
        self.call(message)


_calls: dict = {"calls": None}


def start(parent) -> Calls | None:
    """The tool's window opened: listen for calls (never in the 桌面分身)."""
    if _calls["calls"] is not None or clone_desktop.in_clone():
        return _calls["calls"]
    from ok.core.events import communicate

    calls = Calls(parent)
    communicate.notification.connect(calls.on_notification)
    _calls["calls"] = calls
    return calls


def forget_card() -> None:
    """Another language: the next call makes its card anew (one on screen
    stays, its call is still open)."""
    calls = _calls["calls"]
    if calls is None or calls.card is None:
        return
    if not shiboken6.isValid(calls.card):
        calls.card = None
    elif not calls.card.isVisible():
        calls.card.deleteLater()
        calls.card = None


def call_from_clone(message: str) -> None:
    calls = _calls["calls"]
    if calls is not None:
        calls.call(message, from_clone=True)
