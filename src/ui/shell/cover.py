"""Keeps a dimming overlay the size of the tool window.

Leo 2026-10-21 「以後這種通知 全螢幕也要做適配」: the 救赎之塔/亲密度谈心
walk-through kept the size the window had when it opened, so after 最大化
only the top-left part was dimmed.  Every overlay over the whole window (the
walk-throughs, the 一键完成日常 window, the dimmed dialogs) calls
:func:`follow`, so it covers the window at any size and keeps covering it
while the window is resized, maximized, restored or moved.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QWidget

_EVENTS = (QEvent.Resize, QEvent.Move, QEvent.WindowStateChange, QEvent.Show)


def target_rect(overlay: QWidget, window: QWidget) -> QRect:
    """Where ``overlay`` belongs: the window's inside for a child overlay, the
    window's place on screen for a separate (dialog) one."""
    if overlay.isWindow():
        return window.geometry()
    return window.rect()


class _Follow(QObject):
    def __init__(self, overlay: QWidget, window: QWidget, on_change: Callable[[], None] | None):
        super().__init__(overlay)
        self._overlay = overlay
        self._window = window
        self._on_change = on_change
        window.installEventFilter(self)  # Qt drops it with the overlay
        self.sync()

    def sync(self) -> bool:
        """Fit the overlay to the window; True when it had to move."""
        rect = target_rect(self._overlay, self._window)
        if rect.isEmpty() or self._overlay.geometry() == rect:
            return False
        self._overlay.setGeometry(rect)
        if self._on_change is not None:
            self._on_change()
        return True

    def eventFilter(self, watched, event):
        # Python can empty this object before Qt lets go of it.
        if watched is getattr(self, "_window", None) and event.type() in _EVENTS:
            self.sync()
            if event.type() == QEvent.WindowStateChange:
                # Windows gives the maximized size a moment after the change.
                QTimer.singleShot(0, self.sync)
                QTimer.singleShot(150, self.sync)
        return False


def delete_when_closed(dialog: QDialog) -> None:
    """Delete ``dialog`` once it is closed (accept, reject, Esc, 取消).

    A dialog made with the tool window as parent is otherwise kept by Qt for
    as long as the tool runs: hidden, but still following the window and
    laying itself out on every move, resize and style change.  YES-BD2 #140
    (v0.5.51, 2026-12-17): every 一键完成日常 press left its closed window
    behind, and the tool crashed in that window's layout minutes into the
    run.  The deletion waits for the event loop, so the caller can still read
    the answer right after ``exec()``.
    """
    dialog.finished.connect(dialog.deleteLater)


class OutsideClick(QObject):
    """A click on the dimmed part of ``overlay`` (outside ``inside()``) calls
    ``on_click``: Leo 2027-01-02 「應該要我點主畫面 他就消失 而不是只能點x」.

    Pressed and released outside, so a drag that starts on the panel (a
    slider pulled too far) never closes it.  Three clicks are not meant for
    it: the second half of a double click that opened the window, the click
    that brings the tool back to the front (copying a SendKey from the
    browser, the 收藏清单 into the game), and the click that closes a drop-down
    of the window (Qt sends it on to what is below; the overlay gets Enter
    first).
    """

    ACTIVATE_S = 0.25
    ENTER_S = 0.15

    def __init__(
        self,
        overlay: QWidget,
        inside: Callable[[], QRect | None],
        on_click: Callable[[], None],
    ):
        super().__init__(overlay)
        self._inside = inside
        self._on_click = on_click
        self._pressed = False
        self._quiet_until = 0.0
        overlay.installEventFilter(self)

    def _quiet(self, seconds: float) -> None:
        self._quiet_until = max(self._quiet_until, time.monotonic() + seconds)

    def _is_outside(self, event) -> bool:
        if event.button() != Qt.LeftButton:
            return False
        inside = self._inside()
        return inside is None or not inside.contains(event.position().toPoint())

    def eventFilter(self, _watched, event):
        if not hasattr(self, "_on_click"):  # emptied by Python, as in _Follow
            return False
        kind = event.type()
        if kind == QEvent.Show and not event.spontaneous():
            self._pressed = False
            self._quiet(QApplication.doubleClickInterval() / 1000)
        elif kind == QEvent.WindowActivate:
            self._quiet(self.ACTIVATE_S)
        elif kind == QEvent.Enter:
            self._quiet(self.ENTER_S)
        elif kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            self._pressed = time.monotonic() >= self._quiet_until and self._is_outside(event)
        elif kind == QEvent.MouseButtonRelease:
            pressed, self._pressed = self._pressed, False
            if pressed and self._is_outside(event):
                # After this event is done with: closing can delete the overlay.
                QTimer.singleShot(0, self, self._on_click)
        return False


def follow(
    overlay: QWidget, window: QWidget, on_change: Callable[[], None] | None = None
) -> _Follow:
    """Make ``overlay`` cover ``window`` now and whenever the window changes.

    ``window`` is the tool window (pass ``parent.window()`` for a dialog);
    ``on_change`` runs after each new size, to lay the overlay's own parts out
    again.  It stops by itself when the overlay is deleted.
    """
    return _Follow(overlay, window.window() if overlay.isWindow() else window, on_change)
