"""魂之盘: which board, how many runs, one start button, and how the fights went.

Leo 2026-12-25 「現在有人會做自動魂之盤 … 你能開發嗎」「要確保都能通關 可能要多測幾次」.
The run itself is src/tasks/SoulWagerTask.py; its last fights are read from the
file it keeps, so a run in the 桌面分身 shows here too.
"""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout

from src.tasks.soul_wager import run_state
from src.ui.shell import actions, clone_flow, data, start_place
from src.ui.shell.hero import FLAT, ChipButton, Hero, StartBox
from src.ui.shell.page import Page
from src.ui.shell.widgets import (
    Card,
    Heading,
    OptionRow,
    Select,
    Stepper,
    SwitchRow,
    Text,
    t,
    tf,
    vbox,
)

TASK = "SoulWagerTask"
TITLE = "魂之盘"
HOW = (
    "工具自己买单位、摆棋盘、升级、开战，一盘接一盘打到全部通关。"
    "只花盘里发的金币，不消耗体力和钻石。\n"
    "你自己打到一半的盘不会动；工具打到一半停下，下次会接着打。"
)
MOST_RUNS = 50
COLUMNS = ("棋盘", "最远到", "赢", "输")


def _keys():
    from src.tasks import SoulWagerTask as task_file

    return task_file


def tally(fights: list) -> dict[int, tuple[int, int, int]]:
    """Board -> (furthest stage won, fights won, fights lost)."""
    found: dict[int, tuple[int, int, int]] = {}
    for one in fights:
        try:
            board, stage, won = int(one["board"]), int(one["stage"]), bool(one["won"])
        except (KeyError, TypeError, ValueError):
            continue
        far, wins, losses = found.get(board, (0, 0, 0))
        found[board] = (max(far, stage) if won else far, wins + won, losses + (not won))
    return found


class SoulWagerPage(Page):
    interval = 1500

    def __init__(self, parent=None):
        super().__init__("shellSoulWager", TITLE, "", parent)
        keys = _keys()
        self._stamp = None
        self._tally: dict[int, tuple[int, int, int]] = {}
        self.hero = self.set_hero(Hero(TITLE, height=FLAT))
        self.hero.add_chip(ChipButton("不消耗体力和钻石", "shield", hint=HOW))
        self.now = self.hero.add_chip(ChipButton("", "info"))
        self.start_box = self.hero.set_start(StartBox("开始打", self._pressed, self._pressed))
        self.start_button = self.start_box.button

        card = Card()
        column = vbox(card, (20, 16, 20, 12), 6)
        column.addWidget(Heading("skull", "怎么打", HOW))
        self.board = Select()
        for choice in keys.BOARD_CHOICES:
            self.board.addItem(t(choice), userData=choice)
        self.board.currentIndexChanged.connect(
            lambda index: self._save(keys.BOARD_KEY, keys.BOARD_CHOICES[index])
        )
        column.addWidget(
            OptionRow(keys.BOARD_KEY, self.board, t("选「还没通关的」会照顺序一盘接一盘打。"))
        )
        self.runs = Stepper()
        self.runs.setRange(1, MOST_RUNS)
        self.runs.valueChanged.connect(lambda value: self._save(keys.RUNS_KEY, int(value)))
        hint = t("挑战次数用完就重新打这一盘，打满这个局数还没通关就停。")
        column.addWidget(OptionRow(keys.RUNS_KEY, self.runs, hint, unit="局"))
        self.again = SwitchRow(
            keys.AGAIN_KEY,
            lambda: bool((self._config() or {}).get(keys.AGAIN_KEY)),
            lambda on: self._save(keys.AGAIN_KEY, on),
            t(keys.AGAIN_HINT),
        )
        column.addWidget(self.again)
        self.body.addWidget(card)

        self.record = Card()
        column = vbox(self.record, (20, 16, 20, 14), 10)
        column.addWidget(
            Heading("history", "最近的战绩", tf("最近 {n} 场", n=run_state.FIGHTS_KEPT))
        )
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(len(COLUMNS), 1)
        for index, title in enumerate(COLUMNS):
            grid.addWidget(Text(title, "sub"), 0, index, Qt.AlignLeft | Qt.AlignVCenter)
        self.rows = {}
        for board, choice in enumerate(keys.BOARD_CHOICES[1:], start=1):
            cells = [Text(choice, "h3"), Text("", "h3"), Text("", "h3"), Text("", "h3")]
            for index, cell in enumerate(cells):
                grid.addWidget(cell, board, index, Qt.AlignLeft | Qt.AlignVCenter)
            self.rows[board] = cells
        column.addLayout(grid)
        self.body.addWidget(self.record)
        self.body.addStretch(1)
        self._load()

    # ---- settings -------------------------------------------------------

    def task(self):
        return data.task_by_class_name(TASK)

    def _config(self):
        return getattr(self.task(), "config", None)

    def _save(self, key: str, value) -> None:
        config = self._config()
        if config is not None and config.get(key) != value:
            config[key] = value

    def _load(self) -> None:
        keys = _keys()
        config = self._config() or {}
        choice = config.get(keys.BOARD_KEY, keys.NEXT_BOARD)
        known = choice in keys.BOARD_CHOICES
        self.board.setCurrentIndex(keys.BOARD_CHOICES.index(choice) if known else 0)
        self.runs.setValue(int(config.get(keys.RUNS_KEY) or keys.DEFAULT_RUNS))
        self.refresh()

    # ---- running --------------------------------------------------------

    def keep_page_on_start(self) -> bool:
        """How the fights go is on this page, so a start stays here."""
        return True

    def _pressed(self) -> None:
        task = self.task()
        if self.remote() is not None:
            clone_flow.log_remote_press("stop", "魂之盘页")
            clone_flow.remote_control("stop")
        elif self._running():
            actions.stop(task)
        elif task is not None and not self.start_box.in_clone():
            start_place.start(self.window(), task)
        elif task is not None and not clone_flow.busy_in_clone():
            start_place.start_in_clone(self.window(), task)
        self.refresh()

    def remote(self):
        """The run in the 桌面分身 (seen from outside), else None."""
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        return remote if remote is not None and remote.name == task.name else None

    def _running(self) -> bool:
        """It plays, or waits for the login to be over and then plays."""
        task = self.task()
        return task is not None and (
            data.current_task() is task or getattr(task, "_start_after_login", False)
        )

    def _read_fights(self) -> None:
        try:
            stamp = run_state.FIGHTS_FILE.stat().st_mtime_ns
            if stamp == self._stamp:
                return
            fights = json.loads(run_state.FIGHTS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            stamp, fights = None, []
        self._stamp = stamp
        self._tally = tally(fights if isinstance(fights, list) else [])

    def refresh(self) -> None:
        self._read_fights()
        for board, cells in self.rows.items():
            far, wins, losses = self._tally.get(board, (0, 0, 0))
            shown = (tf("第 {n} 关", n=far) if far else "—", str(wins), str(losses))
            for cell, text in zip(cells[1:], shown, strict=True):
                cell.set_text(text)
            for cell in cells:
                cell.setVisible(bool(wins or losses))
        self.record.setVisible(bool(self._tally))

        task, remote = self.task(), self.remote()
        busy = self._running() or remote is not None
        self.hero.set_title(
            "正在桌面分身里打" if remote is not None else "正在打魂之盘" if busy else TITLE
        )
        info = getattr(remote if remote is not None else task, "info", None) or {}
        line = str(info.get("当前阶段" if busy else f"{TITLE}结果") or "")
        self.now.set_text(line)
        self.now.set_hint(line)
        self.now.setVisible(bool(line))
        self.board.setEnabled(not busy)
        self.runs.setEnabled(not busy)
        self.again.setEnabled(not busy)
        self.start_box.set_busy(busy)
        self.start_button.set_icon_name("square" if busy else "play")
        self.start_button.set_label("停止" if busy else "开始打")
        self.start_button.setEnabled(busy or (task is not None and actions.can_start()))
