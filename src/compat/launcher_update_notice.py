from __future__ import annotations

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices

from src.compat.update_card_ui import launcher_supports_update_check

PATCH_MARKER = "_ok_bd2_launcher_update_notice_enabled"
NOTICE_SHOWN_MARKER = "_ok_bd2_launcher_update_notice_shown"


def launcher_requires_reinstall(version) -> bool:
    return launcher_supports_update_check(version) is False


def launcher_download_url(config: dict) -> str:
    links = config.get("links") or {}
    default_links = links.get("default") or {}
    return str(default_links.get("download") or "").strip()


def show_launcher_update_notice(window, pyappify_module, config) -> None:
    if not launcher_requires_reinstall(getattr(pyappify_module, "pyappify_version", None)):
        return
    download_url = launcher_download_url(config)
    if not download_url:
        return

    version = getattr(pyappify_module, "pyappify_version", "unknown")
    message = (
        f"当前启动器版本为 {version}，版本过旧，无法检查应用更新。\n\n"
        "请重新下载安装包。\n"
        "重新安装不会删除你的任务配置。"
    )
    # The tool's own window: dims the page, a click outside is 稍后提醒.
    from src.ui.shell import ask_box

    if ask_box.ask(window, "需要更新启动器", message, "重新下载最新版", "稍后提醒"):
        QDesktopServices.openUrl(QUrl(download_url))


def show_launcher_swap_hint(window) -> None:
    """旧启动器正在后台换新（慢的网络要几分钟）：让玩家知道有在更新。"""
    from src.compat import launcher_self_update

    if not launcher_self_update.swap_started:
        return
    try:
        from qfluentwidgets import InfoBar, InfoBarPosition

        from src.ui.shell import data

        InfoBar.info(
            data.tr("启动器更新中"),
            data.tr("在后台进行，关掉工具也会完成，下次打开生效"),
            parent=window,
            position=InfoBarPosition.TOP,
            duration=8000,
        )
    except Exception:
        pass


def schedule_notices(window) -> None:
    from src.compat.quiet_scheduled_open import scheduled

    if scheduled():
        return  # 定时启动 opened the tool: nobody at the PC; the next open shows them
    import pyappify

    QTimer.singleShot(
        750,
        lambda: show_launcher_update_notice(window, pyappify, window.config),
    )
    QTimer.singleShot(1500, lambda: show_launcher_swap_hint(window))


def install_launcher_update_notice() -> None:
    from ok.ui.qt.MainWindow import MainWindow

    if getattr(MainWindow, PATCH_MARKER, False):
        return

    original_show_event = MainWindow.showEvent

    def show_event_with_launcher_notice(self, event):
        original_show_event(self, event)
        if getattr(self, NOTICE_SHOWN_MARKER, False):
            return
        setattr(self, NOTICE_SHOWN_MARKER, True)
        schedule_notices(self)

    MainWindow.showEvent = show_event_with_launcher_notice
    setattr(MainWindow, PATCH_MARKER, True)
