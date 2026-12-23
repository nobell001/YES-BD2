"""The white strip under 今天's banner: one cell per item, and the choices
that used to sit in a window over the start button (跑没跑完的 / 跑勾选的, what
to do at the end).  Leo 2026-12-22: 「開始要按兩下不直覺」, so one press starts
and the choices are in sight all the time."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from src.ui.shell import data, motion, start_place, theme
from src.ui.shell.hero import ChipButton
from src.ui.shell.widgets import (
    Button,
    FlowRow,
    InfoTip,
    Segmented,
    Text,
    attach_hint,
    hbox,
    mix,
    t,
    tf,
)

MODE_TICKED = "ticked"
MODE_LEFT = "left"
KEEP, CLOSE = "不关", "关闭游戏"
SHUTDOWN_KEY = "完成日常后自动关机"
GO_ON_KEY = "失败后继续"


class RouteCell(QWidget):
    """One item on the :class:`RouteBar`."""

    REST, GROWN = 10, 16

    def __init__(self, key: str, on_pick: Callable[[str], None] | None, parent=None):
        super().__init__(parent)
        self.key = key
        self._state = self._before = "wait"
        self._on_pick = on_pick
        self._hover = motion.HoverFade(self, self.update)
        self._fade = motion.Tween(self, self.update, 320, 1.0)
        self.setCursor(Qt.PointingHandCursor)

    def set_state(self, name: str, state: str) -> None:
        if name != getattr(self, "_name", None):
            self._name = name
            attach_hint(self, t(name))
        if state != self._state:
            self._before, self._state = self._state, state
            self._fade.go(0.0, animate=False)
            self._fade.go(1.0)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_pick is not None:
            self._on_pick(self.key)
        super().mouseReleaseEvent(event)

    @staticmethod
    def _colour(state: str):
        if state == "run":
            return mix(theme.color("track"), theme.color("primary"), 0.5)
        names = {"done": "primary", "skip": "skip", "fail": "bad", "off": "track"}
        return theme.color(names.get(state, "well2"))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(
            mix(self._colour(self._before), self._colour(self._state), float(self._fade.value))
        )
        high = self.REST + (self.GROWN - self.REST) * float(self._hover.value)
        box = QRectF(0, (self.height() - high) / 2, self.width(), high)
        painter.drawRoundedRect(box, high / 2, high / 2)


class RouteBar(QWidget):
    """One cell per item, in the order they run; it fills up as they end.
    The mouse makes a cell taller and names it, a click opens its item."""

    HIGH, GAP = 18, 4

    def __init__(self, on_pick: Callable[[str], None] | None = None, parent=None):
        super().__init__(parent)
        self._on_pick = on_pick
        self.cells: list[RouteCell] = []
        self.setFixedHeight(self.HIGH)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_cells(self, cells: list[tuple[str, str, str]]) -> None:
        """``(key, name, state)``; wait / run / done / skip / fail, or off:
        not in the run."""
        if [cell.key for cell in self.cells] != [key for key, _name, _state in cells]:
            for cell in self.cells:
                cell.setParent(None)
                cell.deleteLater()
            self.cells = [RouteCell(key, self._on_pick, self) for key, _name, _state in cells]
            for cell in self.cells:
                cell.show()
            self._place()
        for cell, (_key, name, state) in zip(self.cells, cells):
            cell.set_state(name, state)

    def _place(self) -> None:
        step = (self.width() + self.GAP) / max(1, len(self.cells))
        for index, cell in enumerate(self.cells):
            left, right = round(index * step), round((index + 1) * step) - self.GAP
            cell.setGeometry(left, 0, max(2, right - left), self.HIGH)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()


class RunOptions(QWidget):
    """What 开始 will do; every choice is kept as soon as it is pressed."""

    def __init__(self, batch: Callable[[], object], on_changed: Callable[[], None], parent=None):
        """``batch`` gives 一键完成日常's task (its config holds the choices)."""
        super().__init__(parent)
        self._batch = batch
        self._on_changed = on_changed
        # The player's own pick of 跑勾选的 while something is left.
        self._ticked_picked = False
        from src.tasks.DailyBatchTask import (
            CLOSE_CLONE_HOW_OPTIONS,
            CLOSE_CLONE_KEEP,
            CLOSE_WHEN_CLEAN,
            CLOSE_WHEN_OPTIONS,
        )

        self._clone_keep = CLOSE_CLONE_KEEP
        line = hbox(self, (0, 0, 0, 0), 10)
        self.flow = FlowRow(8)
        self.mode = Segmented((MODE_LEFT, MODE_TICKED), MODE_LEFT, small=True)
        attach_hint(self.mode.button(MODE_LEFT), t("做完的会跳过，没勾的不跑"))
        attach_hint(self.mode.button(MODE_TICKED), t("勾到的都跑，做完的也会再跑一次"))
        self.mode.changed.connect(self._mode_picked)
        self.flow.add(self.mode)

        end = QWidget()
        row = hbox(end, (0, 0, 0, 0), 8)
        row.addWidget(Text("做完", "muted"))
        # On this desktop the game closes or stays; the 桌面分身 can also end
        # and open the game again out here (Leo 2026-11-08 「選項是 完成後關閉
        # 遊戲 或是完成後在桌面重開」).
        self.close_here = Segmented((KEEP, CLOSE), KEEP, small=True)
        self.close_here.changed.connect(self._close_here_picked)
        row.addWidget(self.close_here)
        self.close_clone = Segmented(
            (CLOSE_CLONE_KEEP, *CLOSE_CLONE_HOW_OPTIONS), CLOSE_CLONE_KEEP, small=True
        )
        self.close_clone.changed.connect(self._close_clone_picked)
        row.addWidget(self.close_clone)
        self.clone_tip = InfoTip(
            "关闭游戏：分身和游戏一起关。在桌面重开：关掉分身后在你的桌面打开游戏。"
        )
        row.addWidget(self.clone_tip)
        self.flow.add(end)
        # A player asked to close even after a failure (Leo 2026-11-02 「讓他
        # 選擇」); shown only while something closes.
        self.when = Segmented(CLOSE_WHEN_OPTIONS, CLOSE_WHEN_CLEAN, small=True)
        self.when.changed.connect(self._when_picked)
        self.flow.add(self.when)
        self.shutdown = ChipButton("做完关机", checkable=True, solid=True, small=True)
        self.shutdown.toggled.connect(lambda on: self._write(SHUTDOWN_KEY, on))
        self.flow.add(self.shutdown)
        self.go_on = ChipButton(
            "失败后继续", hint="一项失败后继续跑后面的", checkable=True, solid=True, small=True
        )
        self.go_on.toggled.connect(lambda on: self._write(GO_ON_KEY, on))
        self.flow.add(self.go_on)
        line.addWidget(self.flow, 1)
        self.every = Button("", "ghost", on_click=self._every)
        self.every.setProperty("tall", "sm")
        line.addWidget(self.every, 0, Qt.AlignTop)
        start_place.changes.changed.connect(self._place_changed)

    # ------------------------------------------------------------ state

    def _place_changed(self, _place: str) -> None:
        self.sync()

    def _config(self) -> dict:
        return getattr(self._batch(), "config", None) or {}

    def _write(self, key: str, value) -> None:
        config = self._config()
        if config.get(key) != value:
            config[key] = value
        self.sync()

    def closing(self) -> bool:
        """The run will close the game (or the 桌面分身) when it ends."""
        from src.tasks.DailyBatchTask import CLOSE_CLONE_KEY, CLOSE_GAME_KEY

        key = CLOSE_CLONE_KEY if start_place.in_clone() else CLOSE_GAME_KEY
        return bool(self._config().get(key, False))

    def carry_on(self, old: RunOptions) -> None:
        """The player's own pick of 跑勾选的 stays (another language)."""
        self._ticked_picked = old._ticked_picked

    def run_mode(self) -> str:
        return self.mode.value() or MODE_LEFT

    def set_counts(self, left: int, ticked: int, total: int) -> None:
        """``left``: ticked and not done; also decides the choice shown."""
        self.mode.set_label(MODE_LEFT, tf("跑没跑完的 {n} 项", n=left))
        self.mode.set_label(MODE_TICKED, tf("跑勾选的 {n} 项", n=ticked))
        self.mode.button(MODE_LEFT).setEnabled(left > 0)
        if not left:
            self._ticked_picked = False  # a new day starts with what is left
        self.mode.set_value(MODE_TICKED if self._ticked_picked or not left else MODE_LEFT)
        self._all_on = ticked == total
        self.every.set_label("全不选" if self._all_on else "全选")
        self.sync()

    _all_on = True

    def sync(self) -> None:
        from src.tasks.DailyBatchTask import (
            CLOSE_CLONE_HOW_KEY,
            CLOSE_CLONE_JUST,
            CLOSE_CLONE_KEY,
            CLOSE_GAME_KEY,
            CLOSE_GAME_WHEN_KEY,
            CLOSE_WHEN_CLEAN,
        )

        config = self._config()
        clone = start_place.in_clone()
        self.close_here.setVisible(not clone)
        self.close_clone.setVisible(clone)
        self.clone_tip.setVisible(clone)
        self.close_here.set_value(CLOSE if config.get(CLOSE_GAME_KEY) else KEEP)
        how = config.get(CLOSE_CLONE_HOW_KEY) or CLOSE_CLONE_JUST
        self.close_clone.set_value(how if config.get(CLOSE_CLONE_KEY) else self._clone_keep)
        self.when.setVisible(self.closing())
        self.when.set_value(config.get(CLOSE_GAME_WHEN_KEY) or CLOSE_WHEN_CLEAN)
        self.shutdown.set_checked_quietly(bool(config.get(SHUTDOWN_KEY, False)))
        self.go_on.set_checked_quietly(bool(config.get(GO_ON_KEY, True)))

    # ------------------------------------------------------------ presses

    def _mode_picked(self, mode: str) -> None:
        self._ticked_picked = mode == MODE_TICKED
        self._on_changed()

    def _close_here_picked(self, value: str) -> None:
        from src.tasks.DailyBatchTask import CLOSE_GAME_KEY

        self._write(CLOSE_GAME_KEY, value == CLOSE)

    def _close_clone_picked(self, value: str) -> None:
        from src.tasks.DailyBatchTask import CLOSE_CLONE_HOW_KEY, CLOSE_CLONE_KEY

        if value != self._clone_keep:
            self._write(CLOSE_CLONE_HOW_KEY, value)
        self._write(CLOSE_CLONE_KEY, value != self._clone_keep)

    def _when_picked(self, value: str) -> None:
        from src.tasks.DailyBatchTask import CLOSE_GAME_WHEN_KEY

        self._write(CLOSE_GAME_WHEN_KEY, value)

    def _every(self) -> None:
        batch = self._batch()
        for child in data.batch_cards(batch):
            data.set_included(batch, child.key, not self._all_on)
        self._on_changed()
