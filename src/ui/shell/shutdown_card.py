"""「N 秒后自动关机」 card: a run is about to shut the PC down.

Leo 2026-12-30 「時間到可以加」: 自动钓鱼 shuts the PC down when its hours are
up, after a count down that can be cancelled.  The card stays in the corner
over everything with one button, 取消关机: Windows holds toasts back while a
game fills the screen.

The run counts (``task.shutdown_left``, seconds; None: no shutdown coming)
and is told to let it be with ``task.cancel_shutdown()``.
"""

from __future__ import annotations

import shiboken6
from ok.util.logger import Logger
from PySide6.QtCore import QObject, QTimer

from src.ui.shell import data
from src.ui.shell.player_call_card import CallCard
from src.ui.shell.safe import guarded
from src.ui.shell.widgets import t, tf
from src.utils import clone_desktop

logger = Logger.get_logger(__name__)

CHECK_MS = 500


class ShutdownCard(CallCard):
    def __init__(self, on_cancel):
        super().__init__()
        self._on_cancel = on_cancel
        self.hide_button.hide()
        self.ok_button.set_label("取消关机")

    def set_left(self, left: int) -> None:
        title = tf("{n} 秒后自动关机", n=left)
        if self.isVisible():
            self.title.set_text(title)
        else:
            self.set_call(title, t("钓鱼时间到了。不想关机就按「取消关机」。"))

    def dismiss(self) -> None:
        self._on_cancel()
        super().dismiss()


class Watch(QObject):
    """Shows the card while the running task counts down to a shutdown."""

    def __init__(self, parent=None, make_card=ShutdownCard):
        super().__init__(parent)
        self._make_card = make_card
        self.card = None
        self._timer = None
        if parent is not None:
            self._timer = QTimer(self)
            self._timer.timeout.connect(guarded("shutdown card", self.tick))
            self._timer.start(CHECK_MS)

    def tick(self) -> None:
        left = getattr(data.current_task(), "shutdown_left", None)
        if left is None:
            if self.card is not None and shiboken6.isValid(self.card):
                self.card.hide()
                self.card.deleteLater()  # the next one speaks the language of its day
            self.card = None
            return
        if self.card is None or not shiboken6.isValid(self.card):
            self.card = self._make_card(self.cancel)
            self.card.set_left(left)
            self.card.show_card()
        else:
            self.card.set_left(left)

    def cancel(self) -> None:
        task = data.current_task()
        if getattr(task, "shutdown_left", None) is not None:
            logger.info("shutdown cancelled on the card")
            task.cancel_shutdown()


def start(parent) -> Watch | None:
    """The tool's window opened (the tool in the 桌面分身 never shuts down)."""
    return None if clone_desktop.in_clone() else Watch(parent)
