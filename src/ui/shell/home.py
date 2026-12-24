"""今天: everything of the day on one page (Leo 2026-12-22).

Idle: what is left, the choices for the run, the task list and the settings
of the picked item.  While a run goes: its items, the game's picture and the
last log lines.  After it: how it went, the 问题摘要 and what was claimed.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QSizePolicy

from src.tasks import run_report
from src.tasks.map_trade import account_check
from src.ui.shell import (
    accounts_ui,
    actions,
    autorun,
    clone_flow,
    data,
    hotkeys,
    schedule_ui,
    start_place,
)
from src.ui.shell.hero import ChipButton, Hero, StartBox
from src.ui.shell.page import Page
from src.ui.shell.run_panes import ResultPane, RunPane
from src.ui.shell.safe import guarded
from src.ui.shell.task_list import Item, TaskList
from src.ui.shell.task_pane import TaskPane
from src.ui.shell.today_strip import MODE_LEFT, RouteBar, RunOptions
from src.ui.shell.widgets import (
    Button,
    Card,
    attach_hint,
    fmt_clock,
    fmt_minutes,
    hbox,
    t,
    tf,
    vbox,
)
from src.utils import accounts

SUMMARY_TITLE = {
    run_report.ENDED_DONE: "跑完了",
    run_report.ENDED_FAILED: "跑完了，有项目失败",
    run_report.ENDED_ABORTED: "中途停了",
    run_report.ENDED_STOPPED: "手动停止了",
    run_report.ENDED_ERROR: "出错停了",
    run_report.ENDED_SETUP: "没有开始跑",
}
# 停止 with nothing to see here (桌面分身, login wait): how long the
# 「正在停止…」 button stays grey before it can be pressed again.
STOP_GRACE_SECONDS = 20
MAP_KEY = "每周跑图"
PANEL_HEIGHT = 520


def stopped_name(row: dict) -> str:
    """Short name of the item a stopped run will continue from."""
    key = str(row.get("key") or "")
    short = data.CHILD_META.get(key, ("",))[0]
    return t(short or str(row.get("name") or key))


class HomePage(Page):
    interval = 1000

    def __init__(
        self,
        open_task: Callable[[str, str], None],
        navigate: Callable[[str], None],
        account_chip: accounts_ui.AccountChip | None = None,
    ):
        super().__init__("shellHome", "今天")
        self._open_task = open_task
        self._navigate = navigate
        self._mode = ""
        self._summary: dict | None = None
        self._watching_label: str | None = None
        self._watching_started: float | None = None
        self._selected: str | None = None
        self._summary_pick: str | None = None
        self._run_pick: str | None = None  # None: the item running now
        self._asking_account = False
        # Leo 2026-10-10: a press shows at once, or the player keeps pressing.
        self._stop_pressed_at: float | None = None
        self._run_since: float | None = None  # first clock seen in this run
        # (when, account id, progress): a switched account reads its own.
        self._map_cache: tuple[float, str, object] = (0.0, "", None)
        # GitHub issue #4: which game account the records and ticks belong to
        # (the sidebar shows it on every page).
        self.account_chip = account_chip or accounts_ui.AccountChip(self._account_switched, self)
        if account_chip is None:
            self.account_chip.hide()

        self.banner = self.set_hero(Hero("今天", "today", 204, lead=110))
        self._build_buttons()
        self._build_chips()
        self.route = self.banner.set_foot(RouteBar(self._picked))
        # What 开始 will do, on a slim card of its own under the banner.
        self.options = RunOptions(self._batch, self.refresh)
        self.options_card = Card()
        vbox(self.options_card, (18, 6, 12, 6), 0).addWidget(self.options)
        self.body.addWidget(self.options_card)

        columns = hbox(None, (0, 0, 0, 0), 0)
        self.list_card = Card()
        self.list_card.setMinimumHeight(PANEL_HEIGHT)
        inner = vbox(self.list_card, (10, 10, 10, 10), 0)
        self.tasks = TaskList()
        self.tasks.on_pick = self._picked
        self.tasks.on_include = self._set_included
        self.tasks.on_run = self._run_one
        inner.addWidget(self.tasks)
        columns.addWidget(self.list_card, 1)
        self.side_card = side = Card()
        side.setMinimumHeight(PANEL_HEIGHT)
        panes = vbox(side, (18, 14, 18, 14), 0)
        self.pane = TaskPane(
            navigate, self._set_included, self._run_one, self._report_item, self.refresh
        )
        self.running = RunPane(self._follow_run)
        self.result = ResultPane(self._show_saved_report)
        for pane in (self.running, self.pane, self.result):
            pane.hide()
        # Alone or over a picked item's settings, it stays at the top.
        panes.addWidget(self.running, 0, Qt.AlignTop)
        panes.addWidget(self.pane)
        panes.addWidget(self.result)
        columns.addWidget(side, 1)
        for card in (self.list_card, side):
            card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.body.addLayout(columns)
        self.body.addStretch(1)
        start_place.changes.changed.connect(self.refresh_if_shown)

    # ================================================================ banner

    def _build_buttons(self) -> None:
        self.start_box = StartBox("开始", self._start_here, self._start_in_clone)
        self.start_all = self.start_box.button
        # Shown while 「打开就跑」 counts down (Leo 2026-10-09).
        self.cancel_autorun = self.start_box.add(
            Button("取消自动开始", "secondary", on_click=self._cancel_autorun)
        )
        self.cancel_autorun.hide()
        self.banner.set_start(self.start_box)
        self.stop_button = Button("停止", "primary", "square", on_click=self._stop)
        self.pause_button = Button("暂停", "secondary", "pause", on_click=self._pause)
        # Leo 2026-10-06: after a manual Stop, pick up where it stopped.
        self.again_button = Button("", "primary", "play", on_click=self._resume_summary)
        self.home_button = Button("知道了", "secondary", on_click=self._close_summary)
        for big in (self.stop_button, self.again_button):
            big.setProperty("tall", "xl")
        for button in (self.stop_button, self.pause_button, self.again_button, self.home_button):
            button.setMinimumWidth(180)
            button.hide()
            self.banner.side.addWidget(button)

    def _build_chips(self) -> None:
        add = self.banner.add_chip
        self.time_chip = add(ChipButton("", "clock"))
        # Leo 2026-10-22: 定时启动, its week calendar one press away.
        self.schedule_chip = add(ChipButton("定时启动", "calendar-check", self._open_schedule))
        # Leo 2026-10-09: the player chooses here whether opening the tool runs it.
        self.auto_chip = add(
            ChipButton(
                "打开就跑",
                "zap",
                hint="打开启动器或工具后自动开始一键日常，只跑今天还没做的；游戏没开会自己打开并登录",
                checkable=True,
            )
        )
        self.auto_chip.toggled.connect(self._auto_switched)
        # 玩家 2026-11-16, Leo 「開啟程式就跑 和定時跑 都可以選擇是要在桌面還是
        # 桌面分身」: only while 打开就跑 is on.  定时启动 has its own.
        self.auto_clone_chip = add(
            ChipButton(
                "在桌面分身跑",
                "monitor",
                hint="打开工具自动跑时在桌面分身跑；不勾就在桌面跑",
                checkable=True,
            )
        )
        self.auto_clone_chip.toggled.connect(self._clone_switched)
        self.first_chip = add(
            ChipButton(
                "每天仅首次",
                "calendar-check",
                hint="每个游戏日只在首次打开时自动跑分身日常，取消倒数也算一次。可手动补跑，不影响定时启动。",
                checkable=True,
            )
        )
        self.first_chip.toggled.connect(autorun.set_first_only)
        # Leo 2026-10-14 「這裡要可以引導到教學」.
        self.guide_chip = add(
            ChipButton(
                "进不去？看教学",
                "book-open",
                lambda: self._navigate("clone"),
                "会跳出 Windows 确认，请按「是」",
            )
        )
        self.close_chip = add(ChipButton("做完关游戏", "gamepad-2", checkable=True))
        self.close_chip.toggled.connect(self._close_switched)
        self.report_chip = add(
            ChipButton("看报表", "list-checks", lambda: self._navigate("report"))
        )

    def _show_chips(self, *shown: ChipButton) -> None:
        for chip in self.banner.chips.parts():
            chip.setVisible(chip in shown)

    # ================================================================ idle

    @staticmethod
    def _batch():
        return data.task_by_name(data.DAILY_BATCH)

    def _refresh_idle(self) -> None:
        batch = self._batch()
        data.sync_weekly_ticks(batch)
        children = data.batch_cards(batch)
        included = [child for child in children if child.included]
        done = {child.key for child in children if data.child_done(child)}
        remaining = [child for child in included if child.key not in done]
        busy = data.busy() or clone_flow.busy_in_clone()
        self.options.set_counts(len(remaining), len(included), len(children))
        to_run = remaining if self.options.run_mode() == MODE_LEFT else included
        stopped = run_report.stopped_row(run_report.load(data.DAILY_BATCH)) if remaining else None
        if self.options.run_mode() != MODE_LEFT:
            stopped = None

        left = autorun.seconds_left()
        self.banner.set_number(left if left is not None else len(to_run))
        words, hint = self._idle_words(included, remaining, to_run, stopped, left)
        self.set_title(words)
        self.start_all.setToolTip(hint)
        self.start_box.set_busy(False)
        self.start_box.button.set_label(
            "继续" if stopped is not None else "开始" if remaining or not included else "再跑一次"
        )
        self.start_all.setEnabled(batch is not None and bool(to_run) and not busy)
        self.cancel_autorun.setVisible(left is not None)
        self.start_all.setVisible(left is None)
        self._refresh_idle_chips(to_run, clone_flow.busy_in_clone())

        faults = data.faults_today()
        items = [self._item(child, child.key in done, faults) for child in children]
        self.route.set_cells([(item.key, item.name, item.state) for item in items])
        if self._selected not in {child.key for child in children}:
            self._selected = children[0].key if children else None
        self.tasks.set_items(items, self._selected, can_run=not busy)
        child = next((child for child in children if child.key == self._selected), None)
        self.pane.setVisible(child is not None)
        if child is not None:
            self.pane.show_child(child, not busy, data.child_fault(child, faults))

    @staticmethod
    def _idle_words(included, remaining, to_run, stopped, left) -> tuple[str, str]:
        """(the banner's words after the number, the start button's hover note)."""
        if left is not None:
            # Leo 2026-10-09: players must see that it is about to start by itself.
            return "秒后自动开始一键日常", ""
        if not included:
            return "一键日常里没有项目", ""
        if not remaining:
            return "今天的日常都做完了", ""
        if stopped is not None:
            name = stopped_name(stopped)
            return (
                tf("从「{name}」继续", name=name),
                tf("上次在「{name}」手动停止，做完的不会再跑", name=name),
            )
        return ("项还没跑" if len(to_run) == len(remaining) else "项要跑"), ""

    def _refresh_idle_chips(self, to_run: list, in_clone: bool) -> None:
        estimate = data.estimate_seconds(name for child in to_run for name in data.child_names(child))
        again = tf("下次刷新 {next}", next=data.next_refresh_text())
        if in_clone:
            # The tool on the 桌面分身 is running; this one shows its progress.
            self.time_chip.set_text("工具正在桌面分身里跑")
            self.time_chip.set_hint("工具正在桌面分身里跑，这里会跟着更新")
        elif estimate:
            self.time_chip.set_text(tf("约 {time}", time=fmt_minutes(estimate)))
            words = tf("预计 {time}（照上次的用时估算）", time=fmt_minutes(estimate))
            self.time_chip.set_hint(words + "\n" + again)
        else:
            self.time_chip.set_text(again)
            self.time_chip.set_hint("第一次跑，跑完就知道要多久")
        settings = schedule_ui.settings()
        clock, day = schedule_ui.next_text()
        on = settings.enabled and bool(clock)
        self.schedule_chip.set_text(tf("定时 {time}", time=clock) if on else "定时启动")
        self.schedule_chip.set_lit(on)
        trouble = schedule_ui.problem if settings.enabled else ""
        self.schedule_chip.set_icon("circle-alert" if trouble else "calendar-check")
        self.schedule_chip.set_hint(trouble or (day if on else "点这里设置几点自动跑"))
        auto = autorun.enabled()
        self.auto_chip.set_checked_quietly(auto)
        self.auto_clone_chip.set_checked_quietly(autorun.in_clone_chosen())
        shown = [self.time_chip, self.schedule_chip, self.auto_chip]
        if auto and clone_flow.available():
            shown.append(self.auto_clone_chip)
            if autorun.in_clone_chosen():
                self.first_chip.set_checked_quietly(autorun.first_only())
                shown.append(self.first_chip)
        if start_place.in_clone():
            shown.append(self.guide_chip)
        self._show_chips(*shown)

    def _item(self, child: data.Child, done: bool, faults: dict[str, str]) -> Item:
        item = Item(child.key, child.short, child.icon, bool(child.included))
        if not child.included:
            item.state, item.info = "off", "不跑"
            return item
        if done:
            finished = (data.child_record(child) or {}).get("finished")
            item.state, item.info = "done", data.clock_text(finished)
            if child.weekly and data.day_text(finished) != "今天":
                item.info = data.day_text(finished) or item.info  # done earlier this week
            return item
        why = data.child_fault(child, faults)
        if why is not None:
            item.state, item.note = "fail", why
        item.info = self._brief(child)
        if child.weekly and not item.info:
            item.info, item.tone = "每周", "week"
            item.hint = tf(
                "跑过会自动取消勾选，每周{weekday} {time} 自动勾回来", **data.weekly_reset_parts()
            )
        return item

    def _brief(self, child: data.Child) -> str:
        """The one thing worth seeing without opening the item."""
        config = getattr(child.task, "config", None) or {}
        if child.key == "自动PVP" and "竞技场战斗倍数" in config:
            return f"{config.get('竞技场战斗倍数')}× · {config.get('战斗场数')}"
        if child.key == MAP_KEY:
            progress = self._map_progress()
            if progress is not None and progress.cards:
                return f"{progress.cards_done} / {len(progress.cards)}"
        return ""

    def _map_progress(self):
        stamp, cached_for, progress = self._map_cache
        account_id = accounts.current_id()
        if time.time() - stamp > 15 or cached_for != account_id:
            progress = data.map_progress()
            self._map_cache = (time.time(), account_id, progress)
        return progress

    # ------------------------------------------------------------ presses

    def select(self, key: str | None) -> None:
        """Open an item's settings (from another page, a tour)."""
        if key in data.SETTLE_PARTS:
            key = data.SETTLE_KEY
        self._selected = key
        self.leave_summary()
        self.refresh()

    @property
    def form(self):
        """The settings shown now (the tours point at them)."""
        return self.pane.form

    @property
    def _rows(self) -> dict:
        return self.tasks.rows

    def _picked(self, key: str) -> None:
        if self._mode == "summary":
            self._summary_pick = key
        elif self._mode == "idle":
            self._selected = key
        else:
            # Its settings; pressed again, back to following the run.
            self._run_pick = None if key == self._run_pick else key
        self.refresh()

    def _follow_run(self) -> None:
        self._run_pick = None
        self.refresh()

    def _set_included(self, key: str, on: bool) -> None:
        """The icon in the list and the switch beside the settings."""
        data.set_included(data.task_by_name(data.DAILY_BATCH), key, on)
        self.refresh()

    def _clone_switched(self, on: bool) -> None:
        autorun.set_in_clone(on)
        self.refresh()

    def _auto_switched(self, on: bool) -> None:
        autorun.set_enabled(on)
        self.refresh()

    def _cancel_autorun(self) -> None:
        autorun.cancel()
        self.refresh()

    def _open_schedule(self) -> None:
        schedule_ui.ScheduleDialog(self.window()).exec()
        self.refresh()

    def _report_item(self) -> None:
        """一键回报到 GitHub beside an item that failed today: the last run's record."""
        self.result.show_report(run_report.load(data.DAILY_BATCH) or {})
        self.result.report_github()

    def _close_switched(self, on: bool) -> None:
        """做完关游戏 while the run goes: the same choice as before it."""
        from src.tasks.DailyBatchTask import CLOSE_GAME_KEY

        batch = self._batch()
        if batch is not None:
            batch.config[CLOSE_GAME_KEY] = bool(on)

    # ------------------------------------------------------------ starts

    def _run_mode(self) -> str:
        from src.tasks.DailyBatchTask import RUN_MODE_ALL, RUN_MODE_INCOMPLETE

        return RUN_MODE_INCOMPLETE if self.options.run_mode() == MODE_LEFT else RUN_MODE_ALL

    def _start_here(self) -> None:
        actions.start(self._batch(), self.window(), self._run_mode(), here=True)
        self.refresh()

    def _start_in_clone(self) -> None:
        start_place.start_in_clone(self.window(), self._batch(), self._run_mode())
        self.refresh()

    def _run_one(self, key: str) -> None:
        """「只跑这项」: 每日结算 stands for several, so 一键日常 runs with only
        those, each at its own place."""
        from src.tasks.DailyBatchTask import RUN_MODE_ALL
        from src.utils import scheduled_start

        batch = self._batch()
        child = next((child for child in data.batch_cards(batch) if child.key == key), None)
        if child is None:
            return
        if not child.parts:
            start_place.start(self.window(), child.task)
            self.refresh()
            return
        keys = [part.key for part in data.card_parts(child)]
        if start_place.in_clone():
            start_place.start_in_clone(self.window(), batch, RUN_MODE_ALL, items=keys)
        else:
            scheduled_start.set_run_tasks(keys)
            if not actions.start(batch, self.window(), RUN_MODE_ALL, here=True):
                scheduled_start.set_run_tasks(None)
        self.refresh()

    def _start_batch(self, name: str) -> None:
        """What is left of a stopped run."""
        from src.tasks.DailyBatchTask import RUN_MODE_INCOMPLETE

        start_place.start(self.window(), data.task_by_name(name), RUN_MODE_INCOMPLETE)
        self.refresh()

    # ================================================================ accounts

    def _account_switched(self) -> None:
        # Another account's day: its own done items, ticks and last report.
        self._summary = None
        self._mode = ""
        self.refresh()

    def _ask_account(self) -> None:
        """跑图 stopped because its records looked like another account's."""
        try:
            if not account_check.pending_flag():
                return
            account_check.clear_flag()
            dialog = accounts_ui.MismatchDialog(self.window())
            dialog.exec()
            if dialog.choice == dialog.SAME:
                # The player says this is the account: forget this week's
                # 跑图 records (a copy is kept) and go by the screen.
                from src.tasks.map_trade.progress import ProgressStore

                ProgressStore().forget_collection_week()
            elif dialog.choice == dialog.SWITCH:
                self.account_chip.open_menu()
        finally:
            self._asking_account = False
        self.refresh()

    # ================================================================ running

    def _refresh_running(self, report: dict | None, task) -> None:
        now = time.time()
        self.start_box.hide()
        batch_run = report is not None and bool(report.get("rows"))
        self.list_card.setVisible(batch_run)
        self.side_card.setMinimumHeight(PANEL_HEIGHT if batch_run else 0)
        self.route.setVisible(batch_run)
        left = None
        shown_child = None  # the item whose settings the player asked for
        icon = "list-checks"
        if report is not None:
            rows = report.get("rows") or []
            current_key = report.get("current")
            shown_child = next(
                (
                    child
                    for child in data.batch_cards(data.task_by_name(report.get("label") or ""))
                    if child.key == self._run_pick
                ),
                None,
            )
            icon = data.CHILD_META.get(current_key, ("", icon))[1]
            current_row = next((row for row in rows if row.get("key") == current_key), None)
            child_task = self._child_task(report.get("label"), current_key)
            # The list's own word for it: two names for one item confused.
            short = data.CHILD_META.get(current_key, ("",))[0]
            name = t(short) or (current_row.get("name") if current_row else "")
            finished = sum(
                1 for row in rows if row.get("state") not in (run_report.WAIT, run_report.RUN)
            )
            self.banner.set_number(finished, f"/ {len(rows)}")
            left = self._remaining_estimate(rows, now)
            started = report.get("started") or now
            self._show_rows(rows, now, self._run_pick or current_key)
        else:
            child_task = task
            for child in data.batch_cards(self._batch()):
                if child.task is task:
                    icon = data.CHILD_META.get(child.key, ("", icon))[1]
            name = data.tr(str(getattr(task, "name", "")))
            started = getattr(task, "start_time", 0) or None
            self.banner.set_number(None)
        runner = data.current_task()
        remote = bool(getattr(task, "remote", False))
        if remote:
            # Stage and log lines come from the tool in the clone.
            runner = child_task = task
        paused = bool(getattr(runner, "paused", False))
        stopping = self.stopping()
        self._show_stopping(stopping)
        if stopping:
            self.set_title(tf("正在停止：{name}", name=name) if name else "正在停止…")
        elif paused:
            self.set_title(tf("已暂停：{name}", name=name) if name else "已暂停")
        else:
            self.set_title(name or "正在准备")
        self.pause_button.set_label(
            hotkeys.with_key("继续" if paused else "暂停", hotkeys.PAUSE)
        )
        self.pause_button.set_icon_name("play" if paused else "pause")

        # The login and the batch have clocks of their own: the time shown
        # goes on from the first of them, never back.
        self._run_since = min(self._run_since or now, started or now)
        elapsed = fmt_clock(now - self._run_since)
        self.time_chip.set_text(tf("已运行 {time}", time=elapsed))
        self.time_chip.set_hint(tf("预计还要 {time}", time=fmt_minutes(left)) if left else "")
        # Leo 2026-10-09: say the keys (on the buttons), and that 设置 changes them.
        for button in (self.stop_button, self.pause_button):
            attach_hint(button, hotkeys.hint())
        shown = [self.time_chip]
        if batch_run and not remote and report.get("label") == data.DAILY_BATCH:
            from src.tasks.DailyBatchTask import CLOSE_GAME_KEY

            config = getattr(self._batch(), "config", None) or {}
            self.close_chip.set_checked_quietly(bool(config.get(CLOSE_GAME_KEY, False)))
            shown.append(self.close_chip)
        self._show_chips(*shown)
        self.running.refresh(child_task)
        # No settings while it runs, only those of an item picked in the list
        # (Leo 2026-12-22 「正在跑 結果設定頁還開著 很奇怪吧」).
        self.running.set_item(icon, name or t("正在准备"))
        self.running.set_brief(shown_child is not None)
        self.pane.setVisible(shown_child is not None)
        if shown_child is not None:
            self.pane.show_child(shown_child, False, data.child_fault(shown_child, data.faults_today()))

    def _show_rows(self, rows: list[dict], now: float, picked: str | None) -> None:
        """The run's own items in the list and on the strip."""
        items = []
        for row in rows:
            key = str(row.get("key") or "")
            short, icon, _kind = data.CHILD_META.get(key, ("", "circle-dashed", "plain"))
            state = row.get("state") or run_report.WAIT
            item = Item(key, short or t(str(row.get("name") or key)), icon, True, state)
            if state == run_report.RUN and row.get("started"):
                item.info = fmt_clock(now - row["started"])
            elif row.get("duration") is not None:
                item.info = fmt_clock(row["duration"])
            item.note = str(row.get("note") or "")
            items.append(item)
        self.route.set_cells([(item.key, item.name, item.state) for item in items])
        self.tasks.set_items(items, picked, run_view=True)

    @staticmethod
    def _child_task(label: str | None, key: str | None):
        if not key:
            return None
        for child in data.batch_children(data.task_by_name(label or "")):
            if child.key == key:
                return child.task
        return None

    @staticmethod
    def _remaining_estimate(rows: list[dict], now: float) -> float | None:
        total = 0.0
        known = False
        for row in rows:
            state = row.get("state")
            if state not in (run_report.WAIT, run_report.RUN):
                continue
            record = data.last_run(str(row.get("name") or "")) or {}
            duration = record.get("duration")
            if not isinstance(duration, (int, float)) or duration <= 0:
                continue
            known = True
            if state == run_report.RUN and row.get("started"):
                total += max(0.0, duration - (now - row["started"]))
            else:
                total += duration
        return total if known else None

    def _pause(self, source: str = "button") -> None:
        remote = None if data.busy() else clone_flow.remote_task()
        if remote is not None:
            command = "resume" if remote.paused else "pause"
            clone_flow.log_remote_press(command, source)
            clone_flow.remote_control(command)
        else:
            actions.toggle_pause(data.current_task())
        self.refresh()

    def _stop(self, source: str = "button") -> None:
        """The 停止 button and the hotkey.  The button turns into a greyed
        「正在停止…」 before the stop is sent; more presses do nothing until
        the run has ended (or the press got nowhere, see ``stopping``)."""
        if self.stopping():
            return
        if self._mode == "run":
            self._stop_pressed_at = time.monotonic()
            self._show_stopping(True)
            self.stop_button.repaint()  # before the stop, which may take a moment
        if not data.busy() and clone_flow.remote_task() is not None:
            clone_flow.log_remote_press("stop", source)
            clone_flow.remote_control("stop")
        else:
            actions.stop(data.current_task())
        self.refresh()

    def stopping(self) -> bool:
        """停止 was pressed and the run has not ended yet.

        A task here that is still running but no longer enabled is finishing
        its step.  A press with nothing to see (a run in the 桌面分身, or
        waiting for the login) counts for STOP_GRACE_SECONDS: if the run still
        goes on after that, the button can be pressed again."""
        if self._mode != "run":
            return False
        task = data.current_task()
        if task is not None and not getattr(task, "remote", False):
            if not getattr(task, "enabled", True):
                return True
        pressed = self._stop_pressed_at
        return pressed is not None and time.monotonic() - pressed < STOP_GRACE_SECONDS

    def _show_stopping(self, on: bool) -> None:
        self.stop_button.set_label(
            "正在停止…" if on else hotkeys.with_key("停止", hotkeys.STOP)
        )
        self.stop_button.set_icon_name("loader-circle" if on else "square")
        self.stop_button.setEnabled(not on)
        self.pause_button.setEnabled(not on)

    # ================================================================ summary

    def _refresh_summary(self) -> None:
        report = self._summary or {}
        ended = report.get("ended")
        rows = report.get("rows") or []
        finished = report.get("finished") or 0
        setup = ended == run_report.ENDED_SETUP
        done = sum(1 for row in rows if row.get("state") == run_report.DONE)
        failed = sum(1 for row in rows if row.get("state") == run_report.FAIL)
        # A run the 开跑前检查 stopped shows only its reminder (Leo 10-09
        # 「5提醒就好了」): nothing ran, so no numbers and no list.
        self.start_box.hide()
        self.list_card.setVisible(not setup)
        self.route.setVisible(not setup)
        self.banner.set_number(None if setup else done)
        if ended == run_report.ENDED_FAILED:
            self.set_title(tf("完成 {done} 项，{failed} 项失败", done=done, failed=failed))
        else:
            self.set_title(SUMMARY_TITLE.get(ended, "跑完了"))
        when = f"{t(data.day_text(finished))} {data.clock_text(finished)}"
        self.time_chip.set_text(fmt_clock(finished - (report.get("started") or finished)))
        label = t(report.get("label") or "")
        self.time_chip.set_hint(tf("{label} · {when} 结束", label=label, when=when))
        self._show_chips(*([] if setup else [self.time_chip]), self.report_chip)
        stopped = run_report.stopped_row(report)
        again = stopped is not None or (failed > 0 and not setup)
        self.again_button.setVisible(again)
        self.again_button.setEnabled(not data.busy())
        if stopped is not None:
            name = stopped_name(stopped)
            self.again_button.set_label("继续")
            attach_hint(
                self.again_button, tf("按继续会从「{name}」接着跑，做完的不会再跑", name=name)
            )
        elif again:
            self.again_button.set_label("重跑失败的")
            attach_hint(self.again_button, "")
        self._show_rows(rows, finished, self._summary_pick)
        self.result.show_report(report, self._summary_pick)

    def _show_saved_report(self, label: str) -> None:
        report = run_report.load(label)
        if report:
            self._summary = report
            self._summary_pick = None
            self.refresh()

    def show_report(self, report: dict) -> None:
        """Open the 结算 of a saved run (run_alive: the one the tool did not
        live to finish), unless a run is already on screen."""
        if self._mode == "run":
            return
        self._summary = report
        self._summary_pick = None
        self.refresh()

    def _resume_summary(self) -> None:
        label = (self._summary or {}).get("label")
        self._summary = None
        if label:
            self._start_batch(label)
        else:
            self.refresh()

    def _close_summary(self) -> None:
        self._summary = None
        self.refresh()

    def leave_summary(self) -> None:
        """Back to the day's list; a run in progress stays on screen."""
        if self._summary is not None:
            self._close_summary()

    # ================================================================ state

    def carry_on(self, old: HomePage) -> None:
        """Go on where ``old``, this page in the language before, was: the
        run it follows, the 结算 on screen, the item picked."""
        for name in ("_selected", "_summary", "_watching_label", "_watching_started"):
            setattr(self, name, getattr(old, name))
        self.options.carry_on(old.options)
        self.refresh()
        if self._mode != old._mode:
            return  # the run ended (or began) meanwhile
        for name in ("_run_since", "_stop_pressed_at", "_summary_pick", "_run_pick"):
            setattr(self, name, getattr(old, name))
        self.refresh()

    def refresh(self) -> None:
        report = run_report.active()
        task = data.current_task()
        if report is None and task is None:
            # Leo (2026-10-03 13:17): a run on the 桌面分身 is watched and
            # operated here, as if it ran in this tool.
            remote = clone_flow.remote_task()
            if remote is not None:
                report, task = remote.status.get("report"), remote
        self._remote = getattr(task, "remote", False)
        if report is not None:
            self._watching_label = report.get("label")
            self._watching_started = report.get("started")
        elif self._watching_label is not None:
            # The batch just ended: open its 结算 once, never an older run's.
            finished = run_report.load_run(
                self._watching_label, getattr(self, "_watching_started", None)
            )
            # Not saved (closed or crashed mid-run): the home page, not the
            # summary from before.
            self._summary = finished
            self._watching_label = None
            self._watching_started = None
        if report is not None or task is not None:
            mode = "run"
        elif self._summary is not None:
            mode = "summary"
        else:
            mode = "idle"
        if mode != self._mode:
            self._mode = mode
            self._stop_pressed_at = None
            self._summary_pick = None
            self._run_pick = None
            self._run_since = None
            self.side_card.setMinimumHeight(PANEL_HEIGHT)
            self.options_card.setVisible(mode == "idle")
            self.running.setVisible(mode == "run")
            self.result.setVisible(mode == "summary")
            self.pause_button.setVisible(mode == "run")
            self.stop_button.setVisible(mode == "run")
            self.home_button.setVisible(mode == "summary")
            self.again_button.setVisible(False)
            self.cancel_autorun.hide()
            self.result.github_saved.clear()
            if mode == "run":
                self.running.begin()
            if mode == "idle":
                self.start_box.show()
                self.list_card.show()
                self.route.show()
            else:
                self.pane.hide()
        self.account_chip.refresh()
        self.account_chip.set_switchable(mode != "run" and not clone_flow.busy_in_clone())
        if mode == "idle":
            self._refresh_idle()
        elif mode == "run":
            self._refresh_running(report, task)
        else:
            self._refresh_summary()
        if mode != "run" and not self._asking_account and account_check.pending_flag():
            self._asking_account = True
            QTimer.singleShot(0, guarded("ask account", self._ask_account))
