"""设置「最小化到托盘」 on the tool's own window (player 2026-12-04).

ok-script already puts the tool's icon at the bottom right (its tray: 退出,
double-click opens).  This adds:

* with the setting on, a minimised window loses its taskbar button and only
  shows again from the icon (the window stays minimised, see
  ``src.utils.tray_mode``);
* one click on the icon opens the window (ok only opened it on a
  double-click), and so does a click on a notification;
* 「显示」 at the top of the icon's menu.

Never inside the 桌面分身: there the tool keeps out of the game's way by
minimising itself (clone_flow._get_out_of_the_way), and nobody looks there.
The 桌面分身 window outside does the same itself (CloneDesktop.cs).
"""

from __future__ import annotations

from ok import Logger
from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QSystemTrayIcon

from src.ui.shell.safe import guarded
from src.ui.shell.widgets import t
from src.utils import tray_mode

logger = Logger.get_logger(__name__)

# While the button is off the taskbar, look again this often: Windows puts
# every button back when Explorer restarts.
RECHECK_MS = 5000
TIP_TEXT = "YES-BD2 缩到右下角的托盘了，点一下图标就能打开"


def _in_clone() -> bool:
    try:
        from src.utils.clone_desktop import in_clone

        return in_clone()
    except Exception:
        return False


class TrayMinimize(QObject):
    def __init__(
        self,
        window,
        hide_button=tray_mode.hide_taskbar_button,
        show_button=tray_mode.show_taskbar_button,
        enabled=tray_mode.enabled,
    ):
        super().__init__(window)
        self.window = window
        self._hide_button = hide_button
        self._show_button = show_button
        self._enabled = enabled
        self.button_hidden = False
        self.recheck = QTimer(self)
        self.recheck.setInterval(RECHECK_MS)
        self.recheck.timeout.connect(guarded("tray recheck", self.follow))
        window.installEventFilter(self)
        self._hook_tray()
        self._hide_icon_on_quit()

    # ---------------------------------------------------------------- icon

    def _hook_tray(self) -> None:
        tray = getattr(self.window, "tray", None)
        if tray is None:
            return
        tray.activated.connect(guarded("tray click", self._clicked))
        tray.messageClicked.connect(guarded("tray message", self.open_window))
        menu = tray.contextMenu()
        if menu is not None:
            self.show_action = QAction(t("显示"), menu)
            self.show_action.triggered.connect(guarded("tray show", self.open_window))
            first = menu.actions()[0] if menu.actions() else None
            menu.insertAction(first, self.show_action)
            if first is not None:
                menu.insertSeparator(first)

    def retranslate(self) -> None:
        """The icon's menu in the language loaded now."""
        tray = getattr(self.window, "tray", None)
        menu = tray.contextMenu() if tray is not None else None
        if menu is None or not hasattr(self, "show_action"):
            return
        self.show_action.setText(t("显示"))
        # ok's own menu has one entry, 退出 (MainWindow.__init__).
        last = menu.actions()[-1]
        if last is not self.show_action:
            last.setText(self.window.tr("Exit"))

    def _hide_icon_on_quit(self) -> None:
        """Take the icon off as the tool quits.

        ok-script's exit watchdog ends a slow shutdown with os._exit; the
        icon was then left behind as a ghost (2K 2026-12-09: os._exit without
        hiding leaves one, hiding on aboutToQuit first leaves none).
        """
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(guarded("tray hide on quit", self.hide_icon))

    def hide_icon(self, *_signal_args) -> None:
        tray = getattr(self.window, "tray", None)
        if tray is not None:
            tray.hide()

    def _clicked(self, reason) -> None:
        # ok opens the window on a double-click itself.
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.open_window()

    def open_window(self, *_signal_args) -> None:
        window = self.window
        front = getattr(window, "bring_to_front", None)
        if callable(front):
            front()
        else:
            window.showNormal()
            window.raise_()
            window.activateWindow()

    # -------------------------------------------------------------- window

    def eventFilter(self, watched, event) -> bool:
        if watched is self.window and event.type() == QEvent.Type.WindowStateChange:
            # After Qt has finished minimising or restoring.
            QTimer.singleShot(0, guarded("tray follow", self.follow))
        return False

    def follow(self) -> None:
        """Taskbar button off while minimised with the setting on, back otherwise."""
        hwnd = self._hwnd()
        want_hidden = self.window.isMinimized() and self._enabled() and not _in_clone()
        if want_hidden:
            first = not self.button_hidden
            if self._hide_button(hwnd):
                self.button_hidden = True
                if first:
                    logger.info("window minimised to the tray")
                    self._tip_once()
            if not self.recheck.isActive():
                self.recheck.start()
            return
        self.recheck.stop()
        if self.button_hidden:
            self.button_hidden = False
            self._show_button(hwnd)
            logger.info("window back on the taskbar")

    def _hwnd(self) -> int:
        try:
            return int(self.window.winId())
        except Exception:
            return 0

    def _tip_once(self) -> None:
        """The first time only: say where the window went."""
        if tray_mode.tip_shown():
            return
        tray = getattr(self.window, "tray", None)
        if tray is None:
            return
        tray_mode.mark_tip_shown()
        tray.showMessage("YES-BD2", t(TIP_TEXT))


_state: dict = {"tray": None}


def start(window) -> TrayMinimize | None:
    if _state["tray"] is not None:
        return _state["tray"]
    try:
        _state["tray"] = TrayMinimize(window)
        tray_mode.sync_viewer()
    except Exception as error:
        logger.error("tray: minimise to tray not set up", error)
        return None
    return _state["tray"]


def retranslate() -> None:
    tray = _state["tray"]
    if tray is not None:
        tray.retranslate()


def apply_now() -> None:
    """The setting changed: follow it at once (a window already minimised too)."""
    tray = _state["tray"]
    if tray is not None:
        tray.follow()
