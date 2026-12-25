"""今日报表: everything that ran this game day, re-runs side by side (Leo 2026-10-05).

One line per run, the re-runs of a task under its first one: time, task,
which start it came from, what came of it (why it failed, what 跑商 sold and
cooked), how long.  The pictures kept today stand beside the list.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QWidget

from src.tasks import run_log, run_report
from src.tasks.map_trade import trade_gold
from src.ui.shell import data, theme
from src.ui.shell.page import PAGE_GAP, ListScroll, Page
from src.ui.shell.trade_line import GoodsIcon
from src.ui.shell.widgets import (
    SHADOW_MARGINS,
    Card,
    FlowRow,
    IconLabel,
    Picture,
    Separator,
    Text,
    clear_layout,
    empty_state,
    fmt_clock,
    fmt_duration,
    grid_container,
    hbox,
    set_prop,
    t,
    tf,
    vbox,
)
from src.utils import accounts

STATE_TEXT = {run_log.DONE: "完成", run_log.FAIL: "失败", run_log.SKIP: "跳过"}
MARKS = {
    run_log.DONE: ("check", "ok"),
    run_log.FAIL: ("x", "bad"),
    run_log.SKIP: ("minus", "skip"),
}
PICTURE_KINDS = (
    ("settle", "一键进行领到的", "每日结算"),
    ("mail", "邮件领到的", "领取邮件"),
)
# 抽抽乐 is drawn by 每日结算's 一键进行 now (Leo 2026-12-22 「抽抽樂已經合併進
# 一件進行裡面了」): a picture its own task still keeps stands with those.
PICTURES_OF = {"settle": ("settle", "gacha"), "mail": ("mail",)}


def via_text(via: str) -> str:
    return t(str(via or run_log.SINGLE).removeprefix("一键完成"))


def run_line(entry: dict) -> str:
    """'08:39 · 日常 · 完成 · 0:21' for one run."""
    parts = [data.clock_text(entry.get("finished")), via_text(entry.get("via", ""))]
    parts.append(t(STATE_TEXT.get(entry.get("state"), "跳过")))
    if entry.get("duration") is not None:
        parts.append(fmt_clock(entry["duration"]))
    return " · ".join(part for part in parts if part)


def fps_line(labels) -> str:
    """Which FPS tool was open when this run failed."""
    from src.utils import fps_tools

    return tf(fps_tools.FAILED_WITH, names=fps_tools.joined([str(x) for x in labels]))


def header_line(week_seconds: float) -> str:
    """'10月9日 周五 · 游戏日从 08:00 开始 · 本周代跑 3 小时 20 分'.

    Leo 2026-10-09: the week's run time stays small, in this line only.
    """
    line = tf(
        "{date} · 游戏日从 {time} 开始", date=data.today_title(), time=data.daily_reset_clock()
    )
    if week_seconds >= 60:
        week = tf("本周代跑 {time}", time=fmt_duration(round(week_seconds / 60) * 60))
        line = f"{line} · {week}"
    return line


def task_state(runs: list[dict]) -> str:
    """A task counts as done once any run of the day finished it."""
    states = [run.get("state") for run in runs]
    if run_log.DONE in states:
        return run_log.DONE
    return runs[-1].get("state") or run_log.SKIP


def today_pictures(day: str) -> dict[str, list[str]]:
    folder = Path(run_report._image_root()) / day
    found: dict[str, list[str]] = {}
    try:
        files = sorted(folder.glob("*.png"))
    except OSError:
        return found
    for path in files:
        kind = path.name.split("-", 1)[0]
        found.setdefault(kind, []).append(str(path))
    return found


class TradePictures(FlowRow):
    """「卖了 … 做了 …」 of a 跑商 run in one line of small pictures; the name
    and how many are behind each (Leo 2026-10-10)."""

    ICON = 24

    def __init__(self, trade: dict, parent=None):
        super().__init__(4, parent)
        for label, goods, picture in (
            ("卖了", trade.get("sold"), data.item_picture),
            ("做了", trade.get("cooked"), data.dish_picture),
        ):
            goods = [entry for entry in goods or [] if entry]
            if goods:
                self.add(Text(label, "sub"))
            for name, quantity in goods:
                self.add(GoodsIcon(name, picture(name), quantity, self.ICON))


def gold_line(gold: dict | None) -> str:
    """What the run's trade made in gold (Leo 2026-12-24): sales minus stock,
    both told, so a day that sold older stock is not read as pure profit.
    A count the tool could not read is said, never left out."""
    gold = gold or {}
    both = trade_gold.net(gold)
    if both is not None and len(gold) == 2:
        words = "净赚 {net} 金币（卖出 {earned}，进货 {spent}）"
        if both < 0:
            words = "净花 {net} 金币（卖出 {earned}，进货 {spent}）"
        return tf(
            words, net=f"{abs(both):,}", earned=f"{gold['earned']:,}", spent=f"{gold['spent']:,}"
        )
    parts = []
    for key, words, unread in (
        ("earned", "卖出 {n} 金币", "卖出多少金币没读到"),
        ("spent", "进货花了 {n} 金币", "进货花了多少金币没读到"),
    ):
        if key in gold:
            parts.append(t(unread) if gold[key] is None else tf(words, n=f"{gold[key]:,}"))
    return " · ".join(parts)


def has_goods(trade: dict | None) -> bool:
    return any(entry for key in ("sold", "cooked") for entry in (trade or {}).get(key) or [])


class RunCells:
    """One run as a line of the day's table: time, task (only on the task's
    first line), where it started from, what came of it (a mark, and words only
    when there is more to say), how long."""

    HEIGHT = 34

    def __init__(self, grid: QGridLayout, row: int, name: str, run: dict):
        state = run.get("state") or run_log.SKIP
        when = Text(data.clock_text(run.get("finished")), "sub")
        self.name = Text(name, "h3", elide=True)
        via = Text(via_text(run.get("via", "")), "sub")
        took = run.get("duration")
        took = Text(fmt_clock(took) if took is not None else "", "sub")
        for column, widget in enumerate((when, self.name, via)):
            grid.addWidget(widget, row, column, Qt.AlignVCenter if column != 1 else Qt.Alignment())
        grid.addWidget(self._result(run, state), row, 3)
        grid.addWidget(took, row, 4, Qt.AlignVCenter | Qt.AlignRight)
        grid.setRowMinimumHeight(row, self.HEIGHT)

    @staticmethod
    def _result(run: dict, state: str) -> QWidget:
        # Leo 2026-12-22 「報表的完成改成綠勾勾」: the mark says 完成 by itself.
        cell = QWidget()
        line = hbox(cell, (0, 3, 0, 3), 8)
        icon, tone = MARKS.get(state, MARKS[run_log.SKIP])
        mark = IconLabel(icon, 18, tone, 2.6)
        mark.setAccessibleName(t(STATE_TEXT.get(state, STATE_TEXT[run_log.SKIP])))
        line.addWidget(mark, 0, Qt.AlignVCenter)
        column = vbox(None, (0, 0, 0, 0), 2)
        line.addLayout(column, 1)
        column.addStretch(1)
        note = str(run.get("note") or "")
        if note or state != run_log.DONE:
            words = note or STATE_TEXT.get(state, STATE_TEXT[run_log.SKIP])
            column.addWidget(Text(words, "rose" if state == run_log.FAIL else "sub", wrap=True))
        if has_goods(run.get("trade")):
            column.addWidget(TradePictures(run["trade"]))
        made = gold_line((run.get("trade") or {}).get("gold"))
        if made:
            column.addWidget(Text(made, "sub", wrap=True))
        if run.get("fps_tools"):
            column.addWidget(Text(fps_line(run["fps_tools"]), "warn", wrap=True))
        column.addStretch(1)
        return cell


class ReportPage(Page):
    interval = 3000
    # Narrower than this the pictures go under the list.
    BESIDE = 860

    def __init__(self):
        super().__init__("shellReport", "今日报表")
        self.put_sub_beside()
        self._shown_key = None
        self._week_seconds = 0.0

        self.stats = Card()
        stats = hbox(self.stats, (26, 9, 26, 9), 0)
        self.stat_tasks = self._stat(stats, "跑过的项目")
        self.stat_done = self._stat(stats, "完成", "ok")
        self.stat_fail = self._stat(stats, "失败")
        self.stat_runs = self._stat(stats, "执行次数")
        self.body.addWidget(self.stats)

        # The day's 跑商 result, only on a day whose gold is known.
        self.gold_card = Card()
        gold = hbox(self.gold_card, (26, 12, 26, 12), 12)
        gold.addWidget(IconLabel("coins", 20, "ok"), 0, Qt.AlignVCenter)
        self.gold_text = Text("", "h3", wrap=True)
        gold.addWidget(self.gold_text, 1)
        self.body.addWidget(self.gold_card)

        self.empty = Card()
        empty_state(
            self.empty,
            "list-checks",
            "今天还没跑过任务",
            "每次跑完（一键日常、周常或单独执行）都会记在这里。",
        )
        self.body.addWidget(self.empty)

        # The runs on the left, today's pictures beside them.
        self.columns = hbox(None, (0, 0, 0, 0), PAGE_GAP)
        left = vbox(None, (0, 0, 0, 0), 0)
        self.list_card = Card()
        inside = vbox(self.list_card, (20, 6, 8, 6), 0)
        self.scroll = ListScroll()
        inside.addWidget(self.scroll)
        self.lines = QGridLayout(self.scroll.holder)
        self.lines.setContentsMargins(0, 0, 10, 0)
        self.lines.setHorizontalSpacing(14)
        self.lines.setVerticalSpacing(2)
        self.lines.setColumnStretch(1, 3)
        self.lines.setColumnStretch(3, 6)
        self.lines.setColumnMinimumWidth(1, 110)
        left.addWidget(self.list_card)
        left.addStretch(1)
        self.columns.addLayout(left, 19)
        self.side = QWidget()
        side = vbox(self.side, (0, 0, 0, 0), PAGE_GAP)
        self.columns.addWidget(self.side, 10)
        self.body.addLayout(self.columns, 1)
        self.runs: list[RunCells] = []

        self.picture_cards = {}
        for kind, title, sub in PICTURE_KINDS:
            card = Card()
            column = vbox(card, (18, 12, 18, 14), 9)
            head = hbox(None, (0, 0, 0, 0), 10)
            head.addWidget(Text(title, "h2"))
            head.addWidget(Text(tf("{task} · 点图看大图", task=t(sub)), "sub", elide=True), 1)
            column.addLayout(head)
            box, picture_grid = grid_container(140, 8, 2, 88)
            column.addWidget(box)
            side.addWidget(card)
            self.picture_cards[kind] = (card, picture_grid)
        side.addStretch(1)
        self.column.installEventFilter(self)

    @staticmethod
    def _stat(row, label: str, tone: str = "") -> Text:
        if row.count():
            line = QWidget()
            line.setObjectName("statLine")
            line.setFixedWidth(1)
            line.setAttribute(Qt.WA_StyledBackground, True)
            row.addWidget(line)
            row.addSpacing(24)
        value = Text("0", "stat")
        value.animate_changes()
        if tone:
            value.setProperty("tone", tone)
        row.addWidget(value, 0, Qt.AlignVCenter)
        row.addSpacing(14)
        row.addWidget(Text(label, "h3", elide=True), 1, Qt.AlignVCenter)
        return value

    def eventFilter(self, watched, event):
        # The column was laid out anew: where the list starts is known now.
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest):
            QTimer.singleShot(0, self, self._arrange)
        return super().eventFilter(watched, event)

    def _arrange(self) -> None:
        beside = self.column.width() >= self.BESIDE
        way = QBoxLayout.LeftToRight if beside else QBoxLayout.TopToBottom
        if self.columns.direction() != way:
            self.columns.setDirection(way)
        # Stacked, the page scrolls anyway: then the list shows whole.
        self.scroll.set_room(self.room_under(self.scroll, 6 + SHADOW_MARGINS[3]) if beside else None)

    def refresh(self) -> None:
        day = run_log.day_key()
        entries = run_log.entries(day)
        pictures = today_pictures(day)
        key = (
            accounts.current_id(),
            day,
            len(entries),
            entries[-1].get("finished") if entries else None,
            tuple((kind, len(paths)) for kind, paths in sorted(pictures.items())),
        )
        if key != self._shown_key:
            self._week_seconds = run_log.week_seconds()
        self.set_sub(header_line(self._week_seconds))
        if key == self._shown_key:
            return
        self._shown_key = key
        groups = run_log.group_by_task(entries)
        states = [task_state(runs) for _name, runs in groups]
        failed = states.count(run_log.FAIL)
        self.stat_tasks.set_text(str(len(groups)))
        self.stat_done.set_text(str(states.count(run_log.DONE)))
        self.stat_fail.set_text(str(failed))
        set_prop(self.stat_fail, "tone", "bad" if failed else None)
        self.stat_runs.set_text(str(len(entries)))
        made = trade_gold.day_net([(entry.get("trade") or {}).get("gold") for entry in entries])
        self.gold_card.setVisible(made is not None)
        if made is not None:
            words = "今天跑商净赚 {n} 金币" if made >= 0 else "今天跑商净花 {n} 金币"
            self.gold_text.set_text(tf(words, n=f"{abs(made):,}"))
        self.empty.setVisible(not groups)
        self.list_card.setVisible(bool(groups))
        self._fill_lines(groups)
        any_picture = False
        for kind, (card, grid) in self.picture_cards.items():
            paths = [path for own in PICTURES_OF[kind] for path in pictures.get(own) or []]
            shown = self._fill_pictures(grid, paths)
            card.setVisible(shown)
            any_picture = any_picture or shown
        self.side.setVisible(any_picture)

    def _fill_lines(self, groups) -> None:
        clear_layout(self.lines)
        # A grid never forgets a row it once had: its least height goes here.
        for row in range(self.lines.rowCount()):
            self.lines.setRowMinimumHeight(row, 0)
        self.runs = []
        row = 0
        for index, (name, runs) in enumerate(groups):
            if index:
                self.lines.addWidget(Separator(), row, 0, 1, 5)
                row += 1
            for number, run in enumerate(runs):
                self.runs.append(RunCells(self.lines, row, name if not number else "", run))
                row += 1

    def _fill_pictures(self, grid, paths: list[str]) -> bool:
        from src.ui.shell.live_view import PictureDialog

        clear_layout(grid)
        shown = 0
        for path in paths:
            picture = Picture(path, radius=theme.radius(), background="shot")
            if not picture.has_picture():
                continue
            picture.setCursor(Qt.PointingHandCursor)
            picture.clicked.connect(lambda p=path: PictureDialog(p, self).exec())
            grid.addWidget(picture)
            shown += 1
        return shown > 0
