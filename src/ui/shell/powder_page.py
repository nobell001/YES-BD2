"""自动搓粉: which N gear, how far each is enhanced, how many, one start button.

YES-BD2 #166; Leo 2026-12-22 「讓用戶選擇要做哪個n武器 數量 +數 做幾件就好了
武器可以用攻略網裡面的圖」「也可以多選」「要記錄好搓粉進度」「直接用新版ui」.
Pictures first (tick as many as wanted), then a table: one line per ticked
recipe with its own level and count, and under it what comes of it: 「结果：＋粉末
－金币 －天赋神药」 with the game's own pictures (Leo 2026-12-27).  The pieces made
are read from the task's record file, so a run in the 桌面分身 shows here too.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QSizePolicy, QWidget

from src.tasks import powder_plan as plan
from src.ui import text_fit
from src.ui.shell import actions, clone_flow, data, icons, start_place, theme
from src.ui.shell.hero import Hero, StartBox
from src.ui.shell.page import Page
from src.ui.shell.widgets import (
    Bar,
    Card,
    Heading,
    Picture,
    Select,
    Separator,
    Stepper,
    Text,
    TileGrid,
    attach_hint,
    draw_fitted,
    hbox,
    t,
    tf,
    vbox,
)

TASK = "PowderTask"
TITLE = "自动搓粉"
PLAN_KEY = "搓粉清单"
HOW = (
    "先点要做的装备（可以多选），再设每一种强化到 +几、做几件。"
    "按开始后工具在游戏的「装备制作」一次做完制作、强化和分解。\n"
    "只分解这次做出来的装备，背包里原有的不会动。\n"
    "每次按开始都从 0 件重新算起。"
)
ROW_HEIGHT = 36
COLUMNS = ("装备", "强化到", "做几件", "进度")
NUMBERS = "按 BD2DB 的平均值估算；强化有运气成分，实际会有一点出入。"


def short_name(gear: plan.Gear) -> str:
    """The name without the word all ten share, where that word is a long one
    of its own (「Mercenary Sword」 -> 「Sword」); the tooltip has it whole."""
    name = t(gear.name)
    for joint in (" ", "の"):
        if joint in name:
            return name.split(joint, 1)[1]
    return name


class GearTile(QAbstractButton):
    """One recipe: its picture and name; ticked ones framed, with a tick."""

    HEIGHT = 96
    MIN_WIDTH = 78

    def __init__(self, gear: plan.Gear):
        super().__init__()
        self.gear = gear
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(self.MIN_WIDTH)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        attach_hint(self, t(gear.name))
        self.setAttribute(Qt.WA_Hover, True)
        self._picture = QPixmap(str(gear.icon))

    def sizeHint(self) -> QSize:
        return QSize(self.MIN_WIDTH, self.HEIGHT)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        on = self.isChecked()
        whole = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if on:
            painter.setPen(QPen(theme.color("primary"), 2))
        elif self.underMouse() and self.isEnabled():
            painter.setPen(QPen(theme.color("line2"), 2))
        else:
            painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("accent_soft" if on else "inset"))
        painter.drawRoundedRect(whole, 10, 10)
        painter.setOpacity(1.0 if on or self.underMouse() else 0.72)
        draw_fitted(painter, QRectF(8, 7, self.width() - 16, 60), self._picture, self.devicePixelRatioF())
        painter.setOpacity(1.0)
        if on:
            tick = QRectF(self.width() - 25, 7, 18, 18)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("primary"))
            painter.drawEllipse(tick)
            mark = icons.pixmap("check", theme.color("on_primary"), 12, 3)
            painter.drawPixmap(tick.adjusted(3, 3, -3, -3).toRect(), mark)
        font = QFont(painter.font())
        font.setPixelSize(13)
        painter.setFont(font)
        painter.setPen(theme.color("ink" if on else "ink2"))
        room = self.width() - 10
        painter.drawText(
            text_fit.lifted(QRectF(5, 70, room, 20), font),
            Qt.AlignCenter,
            painter.fontMetrics().elidedText(short_name(self.gear), Qt.ElideRight, room),
        )


class CountBox(Stepper):
    """How many: typed, or up and down by the thousand (Leo 2026-12-22
    「真的要搓粉都是用個幾萬件的」)."""

    STEP = 1000

    def _nudge(self, direction: int) -> None:
        # On to the next round number: 10 -> 1,000 -> 2,000.
        value = self.value()
        step = self.STEP if value > self.STEP or direction > 0 else self.STEP // 10
        if direction > 0:
            self.setValue((value // step + 1) * step)
        else:
            self.setValue(((value - 1) // step) * step)

    def _typed(self) -> None:
        digits = "".join(char for char in self._edit.text() if char.isdigit())
        if digits:
            self.setValue(int(digits))
        self._show()

    def _show(self) -> None:
        shown = f"{self.value():,}"
        if self._edit.text() != shown:
            self._edit.setText(shown)


class GearRow:
    """A ticked recipe's cells, one under each heading of the table."""

    def __init__(self, gear: plan.Gear, on_change):
        self.gear = gear
        self.name = QWidget()
        words = hbox(self.name, (0, 0, 0, 0), 10)
        words.addWidget(Picture(str(gear.icon), fixed=QSize(32, 32)))
        label = Text(short_name(gear), "h3")
        attach_hint(label, t(gear.name))
        words.addWidget(label, 1)
        self.level = Select()
        for level in range(plan.MIN_LEVEL, plan.MAX_LEVEL + 1):
            self.level.addItem(f"+{level}", userData=level)
        self.level.setFixedWidth(76)
        attach_hint(self.level, t("强化到 +几再分解；越高一件给的粉末越多，花的金币也越多"))
        self.level.currentIndexChanged.connect(
            lambda index: on_change(gear, "level", plan.MIN_LEVEL + index)
        )
        self.count = CountBox()
        self.count.setRange(plan.MIN_COUNT, plan.MAX_COUNT)
        self.count.setFixedWidth(190)
        attach_hint(self.count, t("可以直接输入，最多 99,999 件；－ ＋ 一次加减 1,000"))
        self.count.valueChanged.connect(lambda value: on_change(gear, "count", int(value)))
        self.progress = QWidget()
        line = hbox(self.progress, (0, 0, 0, 0), 12)
        self.bar = Bar(height=8)
        line.addWidget(self.bar, 1)
        self.made = Text("", "sub")
        self.made.setMinimumWidth(92)
        self.made.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        line.addWidget(self.made)
        self.cells = (self.name, self.level, self.count, self.progress)
        self.name.setFixedHeight(ROW_HEIGHT)

    def set_enabled(self, on: bool) -> None:
        self.level.setEnabled(on)
        self.count.setEnabled(on)

    def show_values(self, level: int, count: int, made: int) -> None:
        for box, now, value, put in (
            (self.level, self.level.currentIndex(), level - plan.MIN_LEVEL, self.level.setCurrentIndex),
            (self.count, self.count.value(), count, self.count.setValue),
        ):
            if now != value:
                box.blockSignals(True)
                put(value)
                box.blockSignals(False)
        made = min(made, count)
        self.made.set_text(tf("已做 {n}", n=f"{made:,}"))
        self.bar.set_value(made / count)


class Outcome(QWidget):
    """「结果：＋粉末 －金币 －天赋神药」, each with its picture in the game;
    「预计」 before a start."""

    PARTS = (("powder", "精炼粉末", "+"), ("gold", "金币", "-"), ("medicine", "天赋神药", "-"))
    PICTURES = {"powder": "powder.png", "gold": "gold.png", "medicine": "pill.png"}

    def __init__(self):
        super().__init__()
        line = hbox(self, (0, 0, 0, 0), 8)
        self.title = Text("", "h3")
        attach_hint(self.title, t(NUMBERS))
        line.addWidget(self.title)
        line.addSpacing(8)
        self.amounts = {}
        for key, name, _sign in self.PARTS:
            picture = Picture(str(plan.ICON_DIR / self.PICTURES[key]), fixed=QSize(34, 34))
            amount = Text("", "h2")
            for part in (picture, amount):
                attach_hint(part, t(name))
            line.addWidget(picture)
            line.addWidget(amount)
            line.addSpacing(18)
            self.amounts[key] = amount
        line.addStretch(1)

    def show_values(self, values: dict, has_result: bool) -> None:
        self.title.set_text("结果：" if has_result else "预计：")
        for key, _name, sign in self.PARTS:
            self.amounts[key].set_text(f"{sign}{values[key]:,}")


class PowderPage(Page):
    interval = 1000

    def __init__(self, parent=None):
        super().__init__("shellPowder", TITLE, "", parent)
        self._stamp = None
        self._progress = plan.Progress()
        self._last = {"level": plan.DEFAULT_LEVEL, "count": plan.DEFAULT_COUNT}

        hero = self.set_hero(Hero(TITLE, "powder", 160))
        self.start_box = hero.set_start(StartBox("开始搓粉", self._pressed, self._pressed))
        self.start_button = self.start_box.button

        # Pictures to tick.
        card = Card()
        column = vbox(card, (20, 16, 20, 18), 12)
        head = Heading("hammer", "选装备", HOW)
        self.chosen_count = head.add(Text("", "muted"))
        column.addWidget(head)
        tiles = TileGrid(None, min_width=GearTile.MIN_WIDTH, spacing=8, max_columns=len(plan.GEARS))
        self.tiles = {}
        for gear in plan.GEARS:
            tile = GearTile(gear)
            tile.toggled.connect(lambda checked, gear=gear: self._tick(gear, checked))
            self.tiles[gear.id] = tile
            tiles.addWidget(tile)
        column.addLayout(tiles)
        self.body.addWidget(card)

        # One line per ticked recipe (Leo 2026-12-22 「有選到的裝備下面才出現」).
        self.rows_card = Card()
        column = vbox(self.rows_card, (20, 14, 20, 14), 10)
        self.grid = QGridLayout()
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(22)
        self.grid.setVerticalSpacing(2)
        self.grid.setColumnMinimumWidth(0, 130)
        self.grid.setColumnStretch(3, 1)
        for index, title in enumerate(COLUMNS):
            label = Text(title, "sub")
            self.grid.addWidget(label, 0, index, Qt.AlignLeft | Qt.AlignVCenter)
        column.addLayout(self.grid)
        self.rows = {}
        for place, gear in enumerate(plan.GEARS, start=1):
            row = GearRow(gear, self._change)
            for index, cell in enumerate(row.cells):
                if index in (1, 2):
                    self.grid.addWidget(cell, place, index, Qt.AlignVCenter)
                else:
                    self.grid.addWidget(cell, place, index)
                cell.hide()
            self.rows[gear.id] = row
        column.addWidget(Separator())
        self.outcome = Outcome()
        column.addWidget(self.outcome)
        self.body.addWidget(self.rows_card)
        self.body.addStretch(1)
        self.refresh()

    # ---- the saved plan ---------------------------------------------------

    def task(self):
        return data.task_by_class_name(TASK)

    def _plan(self) -> dict:
        saved = (getattr(self.task(), "config", None) or {}).get(PLAN_KEY)
        return saved if isinstance(saved, dict) else {}

    def _save_row(self, gear: plan.Gear, **values) -> None:
        config = getattr(self.task(), "config", None)
        if config is None:
            return
        saved = {key: dict(row) for key, row in self._plan().items() if isinstance(row, dict)}
        saved.setdefault(gear.id, {}).update(values)
        config[PLAN_KEY] = saved

    def _tick(self, gear: plan.Gear, on: bool) -> None:
        values = {"on": bool(on)}
        if on and not self._plan().get(gear.id):
            values.update(self._last)  # the same as the one set last, not the default again
        self._save_row(gear, **values)
        self.refresh()

    def _change(self, gear: plan.Gear, key: str, value: int) -> None:
        row = self._plan().get(gear.id)
        self._last = {"level": plan.level_of(row), "count": plan.count_of(row), key: value}
        self._save_row(gear, **{key: value})
        self.refresh()

    # ---- the record --------------------------------------------------------

    def _read_progress(self) -> None:
        path = plan.progress_path()
        try:
            stat = path.stat()
            stamp = (str(path), stat.st_mtime_ns, stat.st_size)
        except OSError:
            stamp = (str(path), 0, 0)
        if stamp != self._stamp:
            self._stamp, self._progress = stamp, plan.load_progress(path)

    # ---- running -----------------------------------------------------------

    def _new_round(self) -> None:
        """Every press of the start button counts from 0 (Leo 2026-12-27
        「就每次搓粉 數據重製就好了」)."""
        progress = plan.load_progress()
        progress.begin(plan.orders(self._plan()))
        plan.save_progress(progress)

    def keep_page_on_start(self) -> bool:
        """How far it got is on this page, so a start stays here."""
        return True

    def _pressed(self) -> None:
        if self.remote() is not None:
            clone_flow.log_remote_press("stop", "搓粉页")
            clone_flow.remote_control("stop")
        elif self._running():
            actions.stop(self.task())
        elif self.start_box.in_clone():
            self.start_in_clone()
        else:
            self.start()
        self.refresh()

    def start(self) -> None:
        task = self.task()
        if task is not None and plan.orders(self._plan()):
            self._new_round()
            start_place.start(self.window(), task)

    def start_in_clone(self) -> None:
        task = self.task()
        if task is not None and plan.orders(self._plan()) and not clone_flow.busy_in_clone():
            self._new_round()
            start_place.start_in_clone(self.window(), task)

    def remote(self):
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        return remote if remote is not None and remote.name == task.name else None

    def _running(self) -> bool:
        task = self.task()
        return task is not None and task.enabled and data.current_task() is task

    def _busy(self) -> bool:
        return self._running() or self.remote() is not None

    def refresh(self) -> None:
        self._read_progress()
        task, saved, progress = self.task(), self._plan(), self._progress
        orders = plan.orders(saved)
        remote = self.remote()
        running = self._running()
        busy = running or remote is not None
        # What the last press came to, for as long as the list is the same.
        made = sum(progress.made(order.gear.id) for order in orders)
        has_result = busy or (made > 0 and progress.is_for(orders))
        self.outcome.show_values(plan.cost(orders, progress if has_result else None), has_result)
        self.chosen_count.set_text(tf("已选 {n} 种", n=len(orders)) if orders else "")

        chosen = [order.gear.id for order in orders]
        for gear_id, tile in self.tiles.items():
            if tile.isChecked() != (gear_id in chosen):
                tile.blockSignals(True)
                tile.setChecked(gear_id in chosen)
                tile.blockSignals(False)
            tile.setEnabled(not busy and task is not None)
        self.rows_card.setVisible(bool(orders))
        for order in orders:
            row = self.rows[order.gear.id]
            row.show_values(order.level, order.count, progress.made(order.gear.id) if has_result else 0)
            row.set_enabled(not busy)
        for gear_id, row in self.rows.items():
            for cell in row.cells:
                cell.setVisible(gear_id in chosen)

        ready = bool(orders) and task is not None and actions.can_start()
        self.start_button.setEnabled(ready or busy)
        self.start_box.set_busy(busy)
        self.start_button.set_icon_name("square" if busy else "play")
        self.start_button.set_label("停止" if busy else "开始搓粉")
        self.hero.set_title(
            "正在桌面分身里搓粉" if remote is not None else "正在搓粉" if running else TITLE
        )
