"""塔洛斯教材: this period's stages (cleared or not) and one start button.

Leo 2026-10-28 「放側邊欄」: its own page in the sidebar.
One tile per stage, nine in a row (two rows for sixteen); a tile says cleared,
not played, failed last time (why on hover) or being played now, and is violet
while the stage will be played.  Leo 2026-10-28 「要可以選擇關卡 預設全選排除打過的」:
a tile is ticked by a click, the stages not cleared are ticked to begin with.
开始打 runs TalosTask (src/tasks/TalosTask.py) on the ticked stages: from
主页, those stages in order, then 任务 → 全部获得.  Leo 2026-11-19 「這個也要能在
桌面分身跑」: with 桌面分身 chosen over the button the same ticks go to the tool in
the clone (src/ui/shell/clone_flow.py); a run there shows here too.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

from src.ui import text_fit
from src.ui.shell import actions, clone_flow, data, icons, motion, start_place, theme
from src.ui.shell.hero import TALL, ChipButton, Hero, StartBox
from src.ui.shell.page import Page
from src.ui.shell.run_chips import StateChip
from src.ui.shell.widgets import (
    SHADOW_MARGINS,
    attach_hint,
    card_body,
    card_picture,
    grid_container,
    mix,
    t,
    tf,
)

TASK = "TalosTask"


def _stages():
    from src.tasks.talos import stages

    return stages


def _progress():
    """This account's cleared and failed stages (empty when unreadable)."""
    stages = _stages()
    try:
        from src.utils import accounts

        return stages.Progress.load(accounts.path(stages.PROGRESS_FILE), stages.edition())
    except Exception:
        return stages.Progress("")


class StageTile(QAbstractButton):
    """One stage: its number, how it stands, and violet while it will be played."""

    STATES = {
        "done": ("check", "已打完"),
        "todo": ("", "没打"),
        "fail": ("x", "上次没打下来"),
        "run": ("loader-circle", "正在打"),
        "unknown": ("", "还没看过"),
        "none": ("", "还没有轴"),  # the guide has no chart for it yet: skipped
    }
    HEIGHT = 142
    MARGIN = 14

    def __init__(self, stage: int, parent=None):
        super().__init__(parent)
        self.stage = stage
        self.state = "todo"
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(tf("第 {n} 关", n=stage))
        self._why = ""
        self._hover = motion.HoverFade(self, self.update)
        self._on = motion.Tween(self, self.update, 200, 0.0)
        self.toggled.connect(lambda on: self._on.go(1.0 if on else 0.0))

    def set_picked(self, picked: bool, enabled: bool) -> None:
        if self.isChecked() != picked:
            self.blockSignals(True)
            self.setChecked(picked)
            self.blockSignals(False)
            self._on.go(1.0 if picked else 0.0)
        self.setEnabled(enabled)
        self.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)

    def word(self) -> str:
        return t(self.STATES[self.state][1])

    def set_state(self, state: str, why: str = "") -> None:
        if (state, why) == (self.state, self._why):
            return
        self.state, self._why = state, why
        attach_hint(self, t(why) if why else "")
        self.update()

    def sizeHint(self) -> QSize:
        left, top, right, bottom = SHADOW_MARGINS
        return QSize(96 + left + right, self.HEIGHT + top + bottom)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        whole = QRectF(self.rect())
        corner = float(theme.shape("card"))
        edge = theme.color("card_line")
        rest = card_picture(self.size(), self.devicePixelRatioF(), edge, corner)
        painter.drawPixmap(QPointF(0, 0), rest)
        box = card_body(whole)
        on, hover = float(self._on.value), float(self._hover.value)
        ground = mix(theme.color("card"), theme.color("primary"), on)
        ink = theme.color("ink3")
        if self.state in ("done", "run"):  # cleared: violet words even when left out
            ink = theme.color("tag_ink")
        ink = mix(ink, theme.color("on_primary"), on)
        painter.setPen(Qt.NoPen)
        painter.setBrush(ground)
        painter.drawRoundedRect(box, corner, corner)

        number = QFont(self.font())
        number.setPixelSize(60)
        theme.thin(number)
        high = QFontMetrics(number).capHeight()
        painter.setPen(ink)
        painter.setFont(number)
        base = box.top() + self.MARGIN + high - 3.0 * (hover if self.isEnabled() else 0.0)
        wide = QFontMetrics(number).horizontalAdvance(str(self.stage))
        painter.drawText(QPointF(box.center().x() - wide / 2, base), str(self.stage))

        icon = self.STATES[self.state][0]
        line = QRectF(box).adjusted(self.MARGIN - 4, 0, -self.MARGIN + 4, -self.MARGIN + 2)
        line.setTop(base + 10)
        small = theme.body_font(self.font())
        small.setPixelSize(theme.size("text_md"))
        painter.setFont(small)
        flags = Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap
        words = line.adjusted(19 if icon else 0, 0, 0, 0)
        taken = painter.boundingRect(words, flags, self.word())
        if icon:  # stands just before the words, the two together in the middle
            shift = (line.width() - taken.width() - 19) / 2 - (taken.left() - words.left())
            words.translate(shift, 0)
            place = QRectF(taken.left() + shift - 19, taken.center().y() - 7, 14, 14)
            icons.paint(painter, place, icon, ink, 2.0)
        painter.drawText(text_fit.lifted(words, small), flags, self.word())


class TalosPage(Page):
    interval = 1500

    def __init__(self, parent=None):
        super().__init__("shellTalos", "塔洛斯教材", "", parent)
        total = _stages().STAGE_COUNT
        self.banner = self.set_hero(Hero("关要打", "talos", TALL))
        self.about = self.banner.add_chip(ChipButton("照内建的轴自动打，打过的跳过", "info"))
        self.about.set_hint(
            tf("本期 {n} 关，照内建的轴自动打；打过的跳过，打完去任务领奖", n=total)
            + "\n"
            + t("游戏停在主页就能开始，打勾的关会照顺序打完")
        )
        self.count = self.banner.add_chip(StateChip())
        self.pick_all = self.banner.add_chip(
            ChipButton("全选", "list-checks", on_click=self._pick_all)
        )
        self.start_box = self.banner.set_start(StartBox("开始打", self.start, self.start_in_clone))
        self.start_button = self.start_box.button

        self.tiles: dict[int, StageTile] = {}
        # One row for nine stages, two even ones for sixteen.
        across = total if total <= 10 else (total + 1) // 2
        self.stages, grid = grid_container(104, 0, across)
        for stage in range(1, total + 1):
            tile = StageTile(stage)
            tile.toggled.connect(lambda on, stage=stage: self._toggled(stage, on))
            self.tiles[stage] = tile
            grid.addWidget(tile)
        self.stages.setProperty("cardEdge", True)  # tiles have a card's shadow room
        self.body.addWidget(self.stages)
        self.body.addStretch(1)
        # The ticked stages; None = the stages not cleared (until a tile is clicked).
        self._picked: set[int] | None = None
        self._cleared: set[int] = set()
        self._was_busy = False
        self._no_record = set(_stages().missing_records())
        start_place.changes.changed.connect(self.refresh_if_shown)

    def task(self):
        return data.task_by_class_name(TASK)

    def picked(self) -> set[int]:
        if self._picked is None:
            return set(self.tiles) - self._cleared
        return set(self._picked)

    def _toggled(self, stage: int, on: bool) -> None:
        picked = self.picked()
        if on:
            picked.add(stage)
        else:
            picked.discard(stage)
        self._picked = picked
        self.refresh()

    def _pick_all(self) -> None:
        self._picked = set() if len(self.picked()) == len(self.tiles) else set(self.tiles)
        self.refresh()

    def start(self) -> None:
        task = self.task()
        picked = sorted(self.picked())
        if task is None or not picked:
            return
        # Untouched ticks: the task reads the list's ✕ itself and plays what
        # is not cleared (a new install doesn't know yet which are).
        task.chosen_stages = self._ticks()
        actions.start(task, self.window(), here=True)
        self.refresh()

    def _ticks(self) -> list[int] | None:
        """The ticked stages for the task; None while untouched (the task
        reads the list's ✕ itself and plays what is not cleared)."""
        return None if self._picked is None else sorted(self.picked())

    def start_in_clone(self) -> None:
        task = self.task()
        if task is None or not self.picked() or data.busy() or clone_flow.busy_in_clone():
            return
        start_place.start_in_clone(self.window(), task, stages=self._ticks())
        self.refresh()

    def remote(self):
        """塔洛斯 running in the 桌面分身 (seen from outside), else None."""
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        if remote is None or remote.name != task.name:
            return None
        return remote

    def refresh(self) -> None:
        progress = _progress()
        task = self.task()
        playing = None
        if task is not None and task.enabled and data.current_task() is task:
            playing = task.stage_picker.current
            progress.cleared |= task.stage_picker.cleared
        remote = self.remote()
        busy = playing is not None or remote is not None
        if self._was_busy and not busy:
            self._picked = None  # a run ended: tick what is still not cleared
        self._was_busy = busy
        self._cleared = set(progress.cleared)
        picked = self.picked()
        for stage, tile in self.tiles.items():
            tile.set_picked(stage in picked, not busy)
            if stage == playing:
                tile.set_state("run")
            elif stage in progress.cleared:
                tile.set_state("done")
            elif stage in progress.failed:
                tile.set_state("fail", progress.failed[stage])
            elif stage in self._no_record:
                tile.set_state("none")
            elif not progress.known:
                tile.set_state("unknown")
            else:
                tile.set_state("todo")
        done = len(progress.cleared)
        total = len(self.tiles)
        if progress.known or done:
            self.count.show_state(
                tf("已打完 {n}/{total}", n=done, total=total) if done else "", "ok"
            )
        else:
            self.count.show_state("开始后先看游戏里打过哪些")
        self.pick_all.setVisible(not busy)
        self.pick_all.set_text("全不选" if len(picked) == total else "全选")
        in_clone = self.start_box.in_clone()
        self.start_box.set_busy(busy)
        self.banner.set_number(None if busy else len(picked))
        if remote is not None:
            self.banner.set_title("正在桌面分身里打")
        elif busy:
            self.banner.set_title("正在打")
        else:
            self.banner.set_title("关要打")
        self.start_button.set_label(
            "正在打" if busy else "开始打" if picked else "勾选要打的关"
        )
        ready = not in_clone or (actions.can_start() and not clone_flow.busy_in_clone())
        self.start_button.setEnabled(task is not None and not busy and bool(picked) and ready)
