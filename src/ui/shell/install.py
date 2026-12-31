"""Puts the new sidebar and pages into ok's main window.

The old navigation is only hidden.  Its pages stay in the stacked widget
but no longer open from the new window: Leo (2026-10-03) wants none of the
old pages kept, and what he uses moved to the new 设置 and 首页.  Installed
from ``Globals.on_show_main_window``, after the other window hooks and
before the window is first shown.
"""

from __future__ import annotations

from collections.abc import Callable

import shiboken6
from ok import Logger
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from src.compat import mica_off
from src.ui.shell import actions, data, theme
from src.ui.shell.motion import PageCover

logger = Logger.get_logger(__name__)

MIN_WIDTH = 940
MIN_HEIGHT = 600
# How often the keep-awake request follows the runs (well under any sleep timeout).
KEEP_AWAKE_CHECK_MS = 5000


LATER_PAGES_DELAY_MS = 100
# Pages are filled one at a time this long apart once the window is up
# (Shell._warm_next_page), so their first opening is as quick as the next ones.
WARM_PAGES_START_MS = 1200
WARM_PAGES_GAP_MS = 120
# After a language change they are built one at a time this long apart: all at
# once the window stood still for a second, just as the player moves on
# (2K 2026-12-23: the sidebar's mark stopped halfway).
NEXT_PAGE_GAP_MS = 30

# A task run on its own that broke off (run_alive): why, as far as known.
SINGLE_CLOSED = "工具意外关闭，没有正常结束。已记进问题回报，可以发给作者看。"
SINGLE_RESTARTED = (
    "之后电脑重新开过机，可能是死机、蓝屏或断电，也可能是自己重启。"
    "已记进问题回报，可以发给作者看。"
)


class LaterPages(dict):
    """The shell's pages; some are made later (see Shell.__init__).

    ``pages[key]`` / ``pages.get(key)`` for a page not made yet makes all the
    waiting ones first, in their order, so a caller never misses one.
    ``items()`` / ``values()`` list the pages made so far.
    """

    def __init__(self, add_page):
        super().__init__()
        self._waiting: list[tuple[str, object]] = []
        # Pages that became a part of another one: old key -> page.
        self.moved: dict[str, str] = {}
        self._add_page = add_page

    def later(self, key: str, make) -> None:
        self._waiting.append((key, make))

    def waiting(self) -> list[str]:
        return [key for key, _ in self._waiting]

    def waiting_no_more(self) -> None:
        """These pages are thrown away: the ones not made yet never are."""
        self._waiting.clear()

    def build_waiting(self) -> None:
        while self._waiting:
            self.build_next()

    def build_next(self) -> None:
        if not self._waiting:
            return
        key, make = self._waiting.pop(0)
        try:
            page = make()
        except Exception as exc:
            logger.error(f"page {key} could not be built", exc)
            return
        dict.__setitem__(self, key, page)
        self._add_page(page)

    def __getitem__(self, key):
        key = self.moved.get(key, key)
        if not dict.__contains__(self, key) and self._waiting:
            self.build_waiting()
        return dict.__getitem__(self, key)

    def get(self, key, default=None):
        key = self.moved.get(key, key)
        if not dict.__contains__(self, key) and self._waiting:
            self.build_waiting()
        return dict.get(self, key, default)

    def __contains__(self, key):
        key = self.moved.get(key, key)
        return dict.__contains__(self, key) or key in self.waiting()


def guarded_build(pages: LaterPages):
    from src.ui.shell.safe import guarded

    return guarded("build the other pages", pages.build_waiting)


class Shell(QObject):
    """Owns the sidebar and the new pages; keeps the sidebar on the shown page."""

    def __init__(self, window):
        super().__init__(window)
        from src.ui.shell import update_marks
        from src.ui.shell.safe import guarded

        self.window = window
        # The bell's dot after an update (Leo 2026-12-22).
        self._update_marks = guarded("update marks", update_marks.begin)()
        self.sidebar, self.pages = self._make_pages()

        # Everything above only builds widgets; from here on the window changes.
        stack = window.stackedWidget
        self._put_in_window()
        _hide_old_navigation(window)
        # ok jumps to 关于 after an update; 更新内容 pops up instead
        # (new_setting_notice.show_update_notes, Leo 2026-12-22).
        window.show_startup_version_change_notice = lambda: None
        _tidy_title_bar(window)
        _use_flat_background(window)
        theme.sync_fluent_accent()
        theme.on_theme_changed(self, theme.sync_fluent_accent)
        if window.minimumWidth() < MIN_WIDTH or window.minimumHeight() < MIN_HEIGHT:
            window.setMinimumSize(
                max(window.minimumWidth(), MIN_WIDTH), max(window.minimumHeight(), MIN_HEIGHT)
            )

        self.cover = PageCover(stack)
        from src.ui.shell.nav_history import BackForward, History

        # 上一页 / 下一页 like a browser (Leo 2026-10-10).
        self.history = History()
        self.back_forward = BackForward(window, self.go_back, self.go_forward)
        _drop_old_touch_guards(window)
        stack.currentChanged.connect(self._on_page_changed)
        self._take_over_start_switch()
        actions.on_started(self._after_start)
        window.switchTo(self.pages["home"])
        self._on_page_changed(stack.currentIndex())
        self._show_crashed_run()
        from src.ui.shell import clone_flow

        clone_flow.run_pending_job_soon()
        clone_flow.watch_paused_startup(window)
        # What the run in the 桌面分身 notifies shows here (player 2026-12-03).
        clone_flow.watch_clone_notices(window)
        from src.ui.shell import player_call_card

        # 「需要你」: a run waiting for the player rings and shows a card
        # (player 2026-12-03 「提示音…弹窗提醒」).
        player_call_card.start(self)
        from src.ui.shell import shutdown_card

        # 自动钓鱼's 「时间到就关机」 counting down (Leo 2026-12-30).
        self._shutdown_watch = shutdown_card.start(self)
        from src.ui.shell import sound_watch

        # 设置「跑的时候游戏静音」 (Leo 2026-10-09).
        self._sound_timer = sound_watch.start(self)
        from src.ui.shell import tray

        # 设置「最小化到托盘」 (player 2026-12-04).
        tray.start(window)
        from src.ui.shell import game_status

        # 设置「游戏里显示执行状态」 (YES-BD2 #60, Leo 2026-10-28).
        self._game_status = game_status.start(self, self._on_hotkey)
        self._start_hotkeys()
        from src.ui.shell import autorun

        # The player's 「打开工具就自动跑」 on 首页 (Leo 2026-10-09), or 定时启动
        # opened the tool (Leo 2026-10-22).
        QTimer.singleShot(1500, self._start_on_open(autorun.schedule_on_open))
        from src.ui.shell import schedule_ui

        # 定时启动 while the tool is open: the Windows task's copy exits then.
        self._schedule_watch = schedule_ui.start_watch(self)
        from src.ui.shell import new_setting_notice

        # Settings an update changed, shown once (Leo 2026-10-12).
        new_setting_notice.schedule(self)
        self._start_keep_awake()
        self._make_later_pages()

    def _start_on_open(self, usual: Callable[[], object]) -> Callable[[], object]:
        """What starts by itself once the tool is open: another program's one
        task (无人值守, ok-manager #162) instead of the player's own."""
        from src.utils import unattended

        if not unattended.active():
            return usual

        def begin():
            from src.ui.shell import unattended_run

            self._unattended_run = unattended_run.begin(self)

        return begin

    # ------------------------------------------------------------ the pages

    def _make_pages(self, let_go: Callable[[], None] | None = None):
        """(sidebar, pages), not in the window yet.  ``let_go`` runs before
        设置 is made: it takes ok's update card over from the page before."""
        from src.ui.shell.fishing_page import FishingPage
        from src.ui.shell.gacha_page import GachaPage
        from src.ui.shell.gather_page import GatherPage
        from src.ui.shell.guide_page import GuidePage
        from src.ui.shell.home import HomePage
        from src.ui.shell.map_page import MapPage
        from src.ui.shell.powder_page import PowderPage
        from src.ui.shell.problem_page import ProblemPage
        from src.ui.shell.report_page import ReportPage
        from src.ui.shell.settings import SettingsPage
        from src.ui.shell.sidebar import Sidebar
        from src.ui.shell.soul_wager_page import SoulWagerPage
        from src.ui.shell.story_page import StoryPage
        from src.ui.shell.talos_page import TalosPage
        from src.ui.shell.trade import TradePage

        # 今天, 设置 and 使用说明 are built before the window shows; the rest
        # right after it showed, or at once when something asks for one
        # (Leo 2026-11-17 「啟動工具的速度可不可以再快一點」: they took 0.7 s).
        pages = LaterPages(self._add_later_page)
        sidebar = Sidebar()
        sidebar.show_updates(self._update_marks)
        sidebar.navigate.connect(self._sidebar_clicked)
        home = HomePage(self.open_task, self.navigate, sidebar.account_chip)
        sidebar.account_switched.connect(home._account_switched)
        pages["home"] = home
        # 任务设定 is the right half of 今天 now (Leo 2026-12-22).
        pages.moved["daily"] = "home"
        pages.later("report", ReportPage)
        pages.later("trade", TradePage)
        pages.later("map", MapPage)
        pages.later("story", StoryPage)
        pages.later("talos", TalosPage)
        pages.later("gacha", GachaPage)
        pages.later("fishing", FishingPage)
        pages.later("gather", GatherPage)
        pages.later("powder", PowderPage)
        pages.later("soul_wager", SoulWagerPage)
        pages["guide"] = GuidePage(self.navigate, sidebar)
        pages.moved["clone"] = "guide"
        pages.later("problem", ProblemPage)
        if let_go is not None:
            let_go()
        # 关于 is part of 设置 (Leo 2026-12-22).  Built at once: it holds the
        # launcher's update check, which reports to the sidebar from the start.
        pages["settings"] = SettingsPage(self.window, sidebar)
        pages.moved["about"] = "settings"
        return sidebar, pages

    def _put_in_window(self) -> None:
        for page in self.pages.values():
            page.setProperty("isStackedTransparent", True)
            self.window.stackedWidget.addWidget(page)
        self.window.hBoxLayout.insertWidget(0, self.sidebar)

    def _make_later_pages(self) -> None:
        """Once the window has painted."""
        QTimer.singleShot(LATER_PAGES_DELAY_MS, guarded_build(self.pages))
        self._warm_waiting: list[str] | None = None
        pages = self.pages
        QTimer.singleShot(WARM_PAGES_START_MS, lambda: self._warm_next_page(pages))

    def _make_next_page(self, pages: LaterPages) -> None:
        if pages is not self.pages:
            return  # another language's pages took their place
        if pages.waiting():
            pages.build_next()
            QTimer.singleShot(NEXT_PAGE_GAP_MS, lambda: self._make_next_page(pages))
            return
        self._warm_waiting = None
        QTimer.singleShot(WARM_PAGES_GAP_MS, lambda: self._warm_next_page(pages))

    def change_language(self) -> bool:
        """The language picked in 设置, at once (Leo 2026-12-23 「有沒有辦法讓
        切語言不要重開」): sidebar and pages are made again in it and take the
        old ones' place.  A run goes on: the pages only show it.  When it
        fails the old pages stay and the player is offered to reopen."""
        window = self.window
        try:
            window.setUpdatesEnabled(False)
            changed = self._remake_pages()
        except Exception as exc:
            logger.error("changing the language failed", exc)
            changed = False
        finally:
            window.setUpdatesEnabled(True)
        if not changed:
            self.pages["settings"]._offer_relaunch()
            return False
        # On screen before the other pages are made (_make_next_page).
        window.repaint()
        return True

    def _remake_pages(self) -> bool:
        from ok import og

        from src.ui import live_language

        app = og.app
        old_locale, locale = app.locale, live_language.saved_locale()
        old_sidebar, old_pages = self.sidebar, self.pages
        settings = old_pages["settings"]
        shown = self.window.stackedWidget.currentWidget()
        shown_key = next((key for key, page in old_pages.items() if page is shown), "home")
        scrolled = settings.verticalScrollBar().value()
        # Not settings.about's: a change that failed has already taken it back.
        card = getattr(getattr(self.window, "about_tab", None), "update_card", None)
        words = live_language.card_words(card) if card is not None else {}

        def let_go() -> None:
            settings.let_go()
            if card is not None:
                live_language.retranslate_card(card, words)

        live_language.load(app, locale)
        try:
            sidebar, pages = self._make_pages(let_go)
        except Exception:
            now = live_language.card_words(card) if card is not None else {}
            live_language.load(app, old_locale)
            if card is not None:
                live_language.retranslate_card(card, now)
            raise
        # From here on the new pages are the tool's.
        old_pages.waiting_no_more()
        for key, page in old_pages.items():
            if key != "settings":
                page.let_go()
        self.sidebar, self.pages = sidebar, pages
        self._put_in_window()
        pages["home"].carry_on(old_pages["home"])
        self.window.switchTo(pages[shown_key])
        sidebar.select(shown_key)
        self.cover.skip()  # the same page, only in other words
        pages["settings"].verticalScrollBar().setValue(scrolled)
        self._drop(old_sidebar, old_pages)
        QTimer.singleShot(LATER_PAGES_DELAY_MS, lambda: self._make_next_page(pages))
        self._retranslate_the_rest()
        return True

    def _drop(self, sidebar: QWidget, pages: LaterPages) -> None:
        self.window.hBoxLayout.removeWidget(sidebar)
        for page in pages.values():
            self.window.stackedWidget.removeWidget(page)
        for widget in (sidebar, *pages.values()):
            widget.hide()
            widget.deleteLater()

    def _retranslate_the_rest(self) -> None:
        """What is on the window or beside it, not on a page."""
        from src.ui.shell import player_call_card, tray
        from src.ui.shell.safe import guarded

        guarded("tray words", tray.retranslate)()
        guarded("call card words", player_call_card.forget_card)()
        bar, report = getattr(self, "_cut_short", (None, None))
        if bar is not None and shiboken6.isValid(bar) and bar.isVisible():
            bar.close()
            guarded("crashed run notice", self._tell_single_cut_short)(report)

    def _show_crashed_run(self) -> None:
        """The last 一键日常 the tool did not live to finish (player
        2026-12-14 「跑到11项左右…自行退出，也没报错」): its 结算 says where
        it broke off, and the 问题回报 keeps the crash log (run_alive)."""
        from PySide6.QtWidgets import QApplication

        from src.tasks import run_alive
        from src.ui.shell.safe import guarded

        app = QApplication.instance()
        if app is not None:
            # Closing the tool mid-run is no 「意外关闭」.
            app.aboutToQuit.connect(guarded("run mark on quit", run_alive.note_quit))
        report = guarded("crashed run", run_alive.recover)()
        if report and report.get("single"):
            # No 结算 of its own: the notice says it, the 问题回报 has the rest.
            guarded("crashed run notice", self._tell_single_cut_short)(report)
            return
        home = self.pages.get("home")
        if report and home is not None and hasattr(home, "show_report"):
            home.show_report(report)

    def _tell_single_cut_short(self, report: dict) -> None:
        """Stays until closed: the player may be away when the tool opens.
        In its own row, not over the page (window_notice)."""
        from src.ui.shell.widgets import t, tf
        from src.ui.shell.window_notice import show_above_page

        name = t(str(report.get("label") or ""))
        bar = show_above_page(
            self.window,
            tf("上次跑「{name}」时断掉了", name=name),
            t(SINGLE_RESTARTED if report.get("pc_restarted") else SINGLE_CLOSED),
        )
        self._cut_short = (bar, report)

    def _warm_next_page(self, pages: LaterPages | None = None) -> None:
        """Fill the next page nobody opened yet, one per turn, while the
        window is idle (Page.warm)."""
        from src.ui.shell.safe import guarded

        pages = self.pages if pages is None else pages
        if pages is not self.pages:
            return  # another language's pages took their place
        if self._warm_waiting is None:
            self._warm_waiting = [key for key in self.pages if key != "home"]
        while self._warm_waiting:
            key = self._warm_waiting.pop(0)
            page = self.pages.get(key)
            warm = getattr(page, "warm", None)
            if callable(warm) and not page.isVisible():
                guarded(f"warm page {key}", warm)()
                break
        if self._warm_waiting:
            QTimer.singleShot(WARM_PAGES_GAP_MS, lambda: self._warm_next_page(pages))

    def _add_later_page(self, page: QWidget) -> None:
        page.setProperty("isStackedTransparent", True)
        self.window.stackedWidget.addWidget(page)

    # ------------------------------------------------------------ keep awake

    def _start_keep_awake(self) -> None:
        """The PC does not sleep while a run goes (Leo 2026-10-09)."""
        from src.ui.shell.safe import guarded

        self._awake_timer = QTimer(self)
        self._awake_timer.timeout.connect(guarded("keep awake", self._keep_awake))
        self._awake_timer.start(KEEP_AWAKE_CHECK_MS)

    def _keep_awake(self) -> None:
        from src.ui.shell import clone_flow
        from src.utils import keep_awake

        task = data.current_task()
        here = (task is not None and task in data.onetime_tasks()) or data.waiting_for_login()
        paused = bool(getattr(task, "paused", False)) if task is not None else False
        level = keep_awake.level_for(
            here, paused, clone_flow.busy_in_clone(), keep_awake.on_clone_desktop()
        )
        keep_awake.apply(level)

    # ------------------------------------------------------------ hotkeys

    hotkey_pressed = Signal(str)

    def _start_hotkeys(self) -> None:
        """暂停/停止 keys anywhere, even with the game in front (Leo 2026-10-09)."""
        from src.ui.shell import hotkeys

        self.hotkey_pressed.connect(self._on_hotkey)  # queued: pressed on the hotkey thread
        hotkeys.start(self.hotkey_pressed.emit)

    def _on_hotkey(self, action: str) -> None:
        from src.ui.shell import clone_flow, hotkeys

        if not data.busy() and clone_flow.remote_task() is not None and not clone_flow.front_is_ours():
            logger.info(f"hotkey {action}: the run is in the 桌面分身 and another app is in front, ignored")
            return
        home = self.pages["home"]
        if action == hotkeys.PAUSE:
            home._pause(source="hotkey")
        elif action == hotkeys.STOP:
            home._stop(source="hotkey")

    # ------------------------------------------------------------ navigation

    def navigate(self, key: str) -> None:
        page = self.pages.get(key)
        if page is not None:
            if key == "clone":
                page.show_topic(key)
            self.window.switchTo(page)

    def go_back(self) -> None:
        self._go(self.history.go_back())

    def go_forward(self) -> None:
        self._go(self.history.go_forward())

    def _go(self, key: str | None) -> None:
        # The page change this causes (now or when the switch animation
        # ends) is not a new step: History expects it.
        if key is not None:
            self.navigate(key)

    def _sidebar_clicked(self, key: str) -> None:
        if key == "home":
            # Leo 2026-10-09: 首页 in the sidebar leaves a finished run's 结算.
            self.pages["home"].leave_summary()
        self.navigate(key)

    def _after_start(self) -> None:
        """A start goes to 首页, unless the page asks to stay."""
        current = self.window.stackedWidget.currentWidget()
        # 循环砍价 is watched on the 跑商 page (Leo 2026-10-11).
        keep = getattr(current, "keep_page_on_start", None)
        if callable(keep) and keep():
            return
        self.navigate("home")

    def open_task(self, page_key: str, task_key: str) -> None:
        page = self.pages.get(page_key)
        if page is None:
            return
        self.navigate(page_key)
        select = getattr(page, "select", None)
        if callable(select):
            select(task_key)

    def _on_page_changed(self, _index: int) -> None:
        current = self.window.stackedWidget.currentWidget()
        for key, page in self.pages.items():
            if page is current:
                self.history.arrived(key)
                self.sidebar.select(key)
                self.cover.play(page)
                return
        if current is getattr(self.window, "about_tab", None):
            # ok opens its old About page after an update; the sidebar's card
            # tells that now (Leo 2026-12-22), so the player stays on 今天.
            QTimer.singleShot(0, lambda: self.navigate("home"))
        elif current is not None:
            # An old page ok itself switched to: its start page (window,
            # capture and interaction lists, developer tools) when the game
            # window was minimized or the game did not start.  Leo 2026-10-10
            # saw it pop up: 「這畫面應該要移除掉」.  Its message still shows
            # as a bar over the window; the page goes to 首页.
            logger.info(f"ok opened an old page ({type(current).__name__}), back to 首页")
            QTimer.singleShot(0, lambda: self.navigate("home"))

    # ------------------------------------------------------------ start / pause

    def _take_over_start_switch(self) -> None:
        """ok jumps to its old task list on start; jump to 首页 instead."""
        from ok.core.events import communicate

        communicate.executor_paused.disconnect(self.window.executor_paused)
        communicate.executor_paused.connect(self._executor_paused)

    def _executor_paused(self, paused: bool) -> None:
        window = self.window
        if not paused and window.stackedWidget.currentWidget() is getattr(
            window, "start_tab", None
        ):
            self.navigate("home")
        window.show_notification(
            window.tr("Start Success.") if not paused else window.tr("Pause Success."), tray=False
        )


def _noop(*_args, **_kwargs) -> None:
    return None


def _drop_old_touch_guards(window) -> None:
    """Take the old pages' touch-scroll guards off the application.

    Every old ok page installs one app-wide Python event filter, so every
    paint, hover and timer event in the whole app ran through a dozen Python
    calls (about 40% of a repaint here).  The old pages no longer open from
    the new window, so their guards only cost time.
    """
    from PySide6.QtWidgets import QAbstractScrollArea, QApplication

    app = QApplication.instance()
    dropped = 0
    for area in window.findChildren(QAbstractScrollArea):
        guard = getattr(area, "_touch_scroll_click_guard", None)
        if guard is not None and app is not None:
            app.removeEventFilter(guard)
            dropped += 1
    logger.info(f"dropped {dropped} old touch-scroll guards")


def _hide_old_navigation(window) -> None:
    """Hide ok's navigation for good, including its pop-over menu mode."""
    nav = window.navigationInterface
    panel = nav.panel
    for target in (nav, panel):
        target.expand = _noop
        target.toggle = _noop
    # The panel watches window resizes to collapse/expand itself.
    window.removeEventFilter(panel)
    if panel.parent() is not nav:
        # A narrow window had already popped the panel over the pages.
        panel.hide()
        panel.setParent(nav)
        panel.move(0, 0)
    nav.hide()


def _tidy_title_bar(window) -> None:
    """The sidebar shows the name; keep the title bar for dragging and buttons."""
    bar = getattr(window, "titleBar", None)
    if bar is None:
        return
    for name in ("iconLabel", "titleLabel"):
        label = getattr(bar, name, None)
        if label is not None:
            label.hide()
    bar.raise_()


def _use_flat_background(window) -> None:
    """Plain ground colour instead of Windows 11 Mica, in both themes."""
    try:
        window.setMicaEffectEnabled(False)
        mica_off.finish(window)
    except Exception as exc:
        logger.warning(f"shell: mica off failed: {exc}")
    window.setCustomBackgroundColor(QColor(theme.LIGHT["bg"]), QColor(theme.DARK["bg"]))


def install_shell(window) -> Shell | None:
    if getattr(window, "_bd2_shell", None) is not None:
        return window._bd2_shell
    try:
        shell = Shell(window)
    except Exception as exc:
        logger.error("new main window pages failed, keeping the old ones", exc)
        return None
    window._bd2_shell = shell
    logger.info("new main window pages installed")
    return shell
