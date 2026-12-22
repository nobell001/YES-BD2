"""What stands beside the task list on 今天 while a run goes (its step and its
last log lines) and after it (what went wrong, the report to the author, what
was claimed)."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from src.tasks import problem_report, run_report
from src.tasks.BaseBD2Task import task_info_snapshot
from src.ui.shell import actions, data, theme
from src.ui.shell.live_view import PictureDialog
from src.ui.shell.problem_page import GithubSaved, ReportActions
from src.ui.shell.widgets import (
    Alert,
    Button,
    Heading,
    Picture,
    Segmented,
    Text,
    grid_container,
    hbox,
    set_prop,
    t,
    tf,
    vbox,
)

LOG_LINES = 14


def summary_switch_text(label: str) -> str:
    """「一键完成日常」 -> 「日常的结果」 for the summary's run switch."""
    short = label.removeprefix("一键完成") or label
    return f"{short}的结果"


class Rule(QWidget):
    """A hairline between the step and the settings below it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(13)

    def paintEvent(self, _event):
        QPainter(self).fillRect(QRectF(0, 2, self.width(), 1), theme.color("line2"))


class RunPane(QWidget):
    """What the run is doing now: the item, its step and its last log lines.

    No picture of the game (Leo 2026-12-22 「可以不用即時桌面 跑的時候」) and no
    settings either (「正在跑 結果設定頁還開著 很奇怪吧」): those of an item come
    only when the player presses it in the list.  ``brief`` is that case: one
    line stands over them, with the way back (``on_back``).
    """

    def __init__(self, on_back: Callable[[], None] | None = None, parent=None):
        super().__init__(parent)
        self._logs: deque = deque(maxlen=LOG_LINES)
        self._last_log = ""
        self._brief = False
        whole = vbox(self, (0, 0, 0, 0), 9)
        self.head = Heading("loader-circle", "")
        self.log_button = self.head.add(
            Button("看日志", "secondary", "scroll-text", "sm", on_click=actions.open_logs)
        )
        whole.addWidget(self.head)
        line = hbox(None, (0, 0, 0, 0), 10)
        self.stage = Text("", "h3", elide=True)
        line.addWidget(self.stage, 3)
        self.latest = Text("", "muted", elide=True)  # brief: beside the step
        line.addWidget(self.latest, 4)
        self.back = Button("回到进度", "secondary", "chevron-left", "sm", on_click=on_back)
        line.addWidget(self.back)
        whole.addLayout(line)
        self.lines = [Text("", "muted", elide=True) for _ in range(LOG_LINES)]
        for text in self.lines:
            whole.addWidget(text)
        self.rule = Rule()
        whole.addWidget(self.rule)
        self._show_parts()

    def set_item(self, icon: str, name: str) -> None:
        """The item running now, on top."""
        self.head.set_icon(icon)
        self.head.set_text(name)

    def set_brief(self, brief: bool) -> None:
        """``brief``: a picked item's settings follow under a hairline."""
        if brief != self._brief:
            self._brief = brief
            self._show_parts()

    def _show_parts(self) -> None:
        self.head.setVisible(not self._brief)
        for part in (self.latest, self.back, self.rule):
            part.setVisible(self._brief)
        for line in self.lines:
            line.setVisible(not self._brief and bool(line.full_text()))

    def begin(self) -> None:
        """Another run: its own log lines."""
        self._logs.clear()
        self._last_log = ""

    def refresh(self, task) -> None:
        from src.ui.shell import game_status

        self.stage.set_text(game_status.stage_text(task) or "正在准备")
        if task is not None:
            text = str(task_info_snapshot(task).get("Log") or "").strip()
            if text and text != self._last_log:
                self._last_log = text
                self._logs.appendleft((data.clock_text(time.time()) + time.strftime(":%S"), text))
        for line, entry in zip(self.lines, list(self._logs) + [None] * LOG_LINES):
            line.set_text(f"{entry[0]}  {entry[1]}" if entry else "")
        self.latest.set_text(self.lines[0].full_text())
        self._show_parts()


class ResultPane(QWidget):
    """After a run: ``show_report`` with the saved report (run_report)."""

    def __init__(self, on_other_run: Callable[[str], None], parent=None):
        super().__init__(parent)
        self._on_other_run = on_other_run
        self._report: dict = {}
        self._shown_key = None
        self._problem_found = False
        self._problem_looked = False
        whole = vbox(self, (0, 0, 0, 0), 12)
        self.head = Heading("list-checks", "这次的结果")
        # Leo 2026-12-15 「跑完日常或中斷時應該就要有個精緻的匯出鍵」: a clean run
        # keeps this small one; a run that did not finish gets the big one.
        self.github_small = self.head.add(
            Button("回报到 GitHub", "secondary", "send", "sm", on_click=self.report_github)
        )
        whole.addWidget(self.head)
        # Leo 2026-10-05: after 周常 the 日常 summary was out of reach; each
        # saved run gets a switch here.
        self.switch_row = hbox(None, (0, 0, 0, 0), 0)
        self.switch: Segmented | None = None
        self._switch_labels: tuple[str, ...] = ()
        whole.addLayout(self.switch_row)

        self.fault = Alert("bad")
        fault = vbox(self.fault, (14, 10, 14, 12), 3)
        self.fault_name = Text("", "h3", wrap=True)
        self.fault_why = Text("", "sub", wrap=True)
        fault.addWidget(self.fault_name)
        fault.addWidget(self.fault_why)
        whole.addWidget(self.fault)

        # Leo 2026-11-04 「報表要說明清楚」: a failed run with an FPS tool open says so.
        self.fps = Alert("warn")
        fps = hbox(self.fps, (12, 10, 14, 10), 8)
        self.fps_text = Text("", "warn", wrap=True)
        fps.addWidget(self.fps_text, 1)
        whole.addWidget(self.fps)

        # Leo 2026-10-09: a run that did not fully finish offers its 问题摘要 here.
        self.problem = ReportActions(150)
        whole.addWidget(self.problem)
        self.github_big = Button("一键回报到 GitHub", "primary", "send", "lg", on_click=self.report_github)
        whole.addWidget(self.github_big)
        self.github_saved = GithubSaved()
        whole.addWidget(self.github_saved)

        # Leo 2026-12-03: what 每日结算's 一键进行 gave (抽抽乐 too).
        self.settle, self.settle_grid = self._pictures("一键进行领到的", "每日结算 · 点图看大图")
        self.mail, self.mail_grid = self._pictures("邮件领到的", "领取邮件 · 点图看大图")
        whole.addWidget(self.settle)
        whole.addWidget(self.mail)
        whole.addStretch(1)

    @staticmethod
    def _pictures(title: str, sub: str):
        box = QWidget()
        column = vbox(box, (0, 4, 0, 0), 8)
        head = hbox(None, (0, 0, 0, 0), 8)
        head.addWidget(Text(title, "h3"))
        head.addWidget(Text(sub, "muted"), 1)
        column.addLayout(head)
        pictures, grid = grid_container(150, 8, 3, 92)
        column.addWidget(pictures)
        return box, grid

    # ------------------------------------------------------------ show

    def show_report(self, report: dict, picked: str | None = None) -> None:
        """``picked``: the row pressed in the list, its reason shows first."""
        self._report = report
        ended = report.get("ended")
        finished = report.get("finished") or 0
        rows = report.get("rows") or []
        setup = ended == run_report.ENDED_SETUP
        stopped = run_report.stopped_row(report)
        bad = next((row for row in rows if row.get("state") == run_report.FAIL), None)
        failed = ended == run_report.ENDED_ERROR or bad is not None
        unfinished = not setup and (failed or ended != run_report.ENDED_DONE)

        told = next((row for row in rows if picked and row.get("key") == picked), None)
        if told is None or not told.get("note"):
            told = bad
        notice = report.get("notice") or ""
        self.fault.setVisible(bool(told) or bool(notice))
        is_bad = told is not None and told.get("state") == run_report.FAIL
        set_prop(self.fault, "alert", "bad" if is_bad else "info")
        if told is not None:
            name = t(str(told.get("name") or told.get("key") or ""))
            self.fault_name.set_text(tf("「{name}」没做完", name=name) if is_bad else name)
            self.fault_why.set_text(str(told.get("note") or "") or notice)
        else:
            self.fault_name.set_text(notice)
            self.fault_why.set_text("")
        self.fault_why.setVisible(bool(self.fault_why.full_text()))
        self.fault_name.setVisible(bool(self.fault_name.full_text()))

        fps = not setup and failed and bool(report.get("fps_tools"))
        if fps:
            from src.ui.shell.report_page import fps_line

            self.fps_text.set_text(fps_line(report["fps_tools"]))
        self.fps.setVisible(fps)

        key = (report.get("label"), finished)
        if key != self._shown_key:
            self._shown_key = key
            self.github_saved.clear()  # another run: its file is not this one
            images = report.get("images") or {}
            self.settle.setVisible(self._fill(self.settle_grid, images.get("settle") or []))
            self.mail.setVisible(self._fill(self.mail_grid, images.get("mail") or []))
            self._problem_found = False
            self._problem_looked = False
        # A stop the player pressed is not a problem to report: the run stays
        # in the 回报问题 page, but the results show no card (Leo 10-09).
        reportable = ended not in (
            run_report.ENDED_DONE, run_report.ENDED_STOPPED, run_report.ENDED_SETUP
        )
        if reportable and not self._problem_found and (
            not self._problem_looked or time.time() - finished < 60
        ):
            # The record is written just after the batch's report; look again
            # until it is there (a few seconds at most).
            self._problem_looked = True
            record = problem_report.find(report.get("label"), finished)
            self._problem_found = record is not None
            self.problem.set_record(record)
        problem = reportable and self._problem_found
        self.problem.setVisible(problem)
        # Stopped by hand: nothing broke, the small button is enough.
        by_hand = ended == run_report.ENDED_STOPPED and not failed
        self.github_big.setVisible(unfinished and not problem and not by_hand)
        self.github_small.setVisible((not unfinished or by_hand) and not setup)
        self.stopped = stopped
        self._refresh_switch(report.get("label"))

    stopped: dict | None = None

    def _fill(self, grid, paths: list[str]) -> bool:
        while grid.count():
            item = grid.takeAt(0)
            # A spacer has no widget (live 2K 2026-10-22: the refresh after
            # a stopped run crashed here).
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        shown = 0
        for path in paths:
            picture = Picture(path, radius=theme.size("corner_small"), background="shot")
            if not picture.has_picture():
                continue
            picture.setCursor(Qt.PointingHandCursor)
            picture.clicked.connect(lambda p=path: PictureDialog(p, self).exec())
            grid.addWidget(picture)
            shown += 1
        return shown > 0

    def _refresh_switch(self, current: str | None) -> None:
        labels = tuple(str(r.get("label") or "") for r in run_report.saved() if r.get("label"))
        if labels != self._switch_labels:
            self._switch_labels = labels
            if self.switch is not None:
                self.switch.setParent(None)
                self.switch.deleteLater()
                self.switch = None
            if len(labels) > 1:
                self.switch = Segmented(
                    labels, current, labels={label: summary_switch_text(label) for label in labels}
                )
                self.switch.changed.connect(self._on_other_run)
                self.switch_row.addWidget(self.switch)
                self.switch_row.addStretch(1)
        if self.switch is not None:
            self.switch.set_value(current)

    def report_github(self) -> None:
        """This run's 问题摘要 (any run, a finished one too), or the logs alone
        when none was kept, straight to the one-click GitHub report."""
        report = self._report
        record = problem_report.find(report.get("label"), report.get("finished"))
        self.github_saved.run(self, record)
