"""自动采集: when to stop, what to gather, what came of it, one start.

Leo 2026-12-30 「能搞个自动家园采矿砍木头之类的吗」, and 「介面可以」 to the
picture of this page.  开始采集 runs GatherTask (src/tasks/GatherTask.py), here
or in the clone.  一键日常也采一轮 is 一键日常's own tick for it: the same
switch as the card on 今天.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from src.ui.shell import actions, clone_flow, data, icons, start_place, theme
from src.ui.shell.fishing_page import HourSteps, LakeHero
from src.ui.shell.hero import ART_DIR, ChipButton, StartBox
from src.ui.shell.page import PAGE_GAP, Page
from src.ui.shell.trade_assets import StepRow, hold
from src.ui.shell.widgets import (
    Card,
    Heading,
    InfoTip,
    Segmented,
    SwitchRow,
    TileGrid,
    attach_hint,
    draw_fitted,
    t,
    tf,
    vbox,
)

TASK = "GatherTask"
PICTURES = ART_DIR.parent / "gather"
# What each place gives, the game's names (scene.ITEMS) and their pictures.
ORES = (
    ("石头", "stone"),
    ("铜矿石", "copper"),
    ("铁矿石", "iron"),
    ("银矿石", "silver"),
    ("金矿石", "gold"),
)
WOODS = (("树枝", "branch"), ("普通木材", "lumber"), ("坚硬木材", "hardwood"))


def _keys():
    from src.tasks import GatherTask as task_file

    return task_file


def _picture(name: str) -> QPixmap:
    return QPixmap(str(PICTURES / f"{name}.png"))


class SiteHero(LakeHero):
    """The banner with the quarry and the forest themselves in the circle."""

    def picture(self) -> QPixmap:
        return QPixmap(str(ART_DIR / "gather.jpg"))

    def part(self, picture: QPixmap, area: QRectF) -> QRectF:
        """Its middle, as much as the banner's shape takes."""
        wide, tall = float(picture.width()), picture.width() * area.height() / area.width()
        if tall > picture.height():
            tall = float(picture.height())
            wide = tall * area.width() / area.height()
        return QRectF((picture.width() - wide) / 2, (picture.height() - tall) / 2, wide, tall)


class SiteTile(QAbstractButton):
    """One place: its tool, its name and what comes of it; ticked = go there."""

    HEIGHT = 112
    MIN_WIDTH = 250

    def __init__(self, tool: str, name: str, items):
        super().__init__()
        self.name = name
        self._tool = _picture(tool)
        self._items = [_picture(picture) for _name, picture in items]
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(self.MIN_WIDTH)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_Hover, True)
        attach_hint(self, "、".join(t(item) for item, _picture_name in items))

    def sizeHint(self) -> QSize:
        return QSize(300, self.HEIGHT)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        on, ratio = self.isChecked(), self.devicePixelRatioF()
        over = self.underMouse() and self.isEnabled()
        if on:
            painter.setPen(QPen(theme.color("primary"), 2))
        else:
            painter.setPen(QPen(theme.color("line2"), 2) if over else Qt.NoPen)
        painter.setBrush(theme.color("accent_soft" if on else "inset"))
        painter.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 12, 12)
        painter.setOpacity(1.0 if on or over else 0.6)
        draw_fitted(painter, QRectF(16, 16, 80, 80), self._tool, ratio)
        for place, picture in enumerate(self._items):
            draw_fitted(painter, QRectF(114 + place * 46, 56, 38, 38), picture, ratio)
        painter.setOpacity(1.0)
        font = QFont(painter.font())
        font.setPixelSize(18)
        painter.setFont(theme.strong(font))
        painter.setPen(theme.color("ink" if on else "ink2"))
        room = self.width() - 114 - 44
        words = painter.fontMetrics().elidedText(t(self.name), Qt.ElideRight, room)
        painter.drawText(QRectF(114, 16, room, 28), Qt.AlignVCenter | Qt.AlignLeft, words)
        if on:
            tick = QRectF(self.width() - 34, 12, 22, 22)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("primary"))
            painter.drawEllipse(tick)
            mark = icons.pixmap("check", theme.color("on_primary"), 14, 3)
            painter.drawPixmap(tick.adjusted(4, 4, -4, -4).toRect(), mark)


class ItemTile(QWidget):
    """One thing gathered and how many of it."""

    HEIGHT = 104
    MIN_WIDTH = 84

    def __init__(self, name: str, picture: str):
        super().__init__()
        self.name = name
        self.count = 0
        self._picture = _picture(picture)
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(self.MIN_WIDTH)
        attach_hint(self, t(name))

    def set_count(self, count: int) -> None:
        if count != self.count:
            self.count = count
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("inset"))
        painter.drawRoundedRect(QRectF(self.rect()), 10, 10)
        painter.setOpacity(1.0 if self.count else 0.45)
        draw_fitted(painter, QRectF(8, 8, self.width() - 16, 44), self._picture, self.devicePixelRatioF())
        painter.setOpacity(1.0)
        font = QFont(painter.font())
        font.setPixelSize(16)
        painter.setFont(theme.strong(font, digits=True))
        painter.setPen(theme.color("ink" if self.count else "ink2"))
        number = f"+{self.count:,}" if self.count else "0"
        painter.drawText(QRectF(0, 55, self.width(), 22), Qt.AlignCenter, number)
        font = QFont(self.font())
        font.setPixelSize(12)
        painter.setFont(font)
        painter.setPen(theme.color("ink2"))
        room = self.width() - 6
        words = painter.fontMetrics().elidedText(t(self.name), Qt.ElideRight, room)
        painter.drawText(QRectF(3, 77, room, 20), Qt.AlignCenter, words)


class GatherPage(Page):
    interval = 1000

    def __init__(self, parent=None):
        super().__init__("shellGather", "自动采集", "", parent)
        keys = _keys()
        self.banner = self.set_hero(SiteHero("采到你按停止"))
        self.stop_at = self.banner.add_chip(Segmented(keys.STOP_CHOICES))
        self.stop_at.changed.connect(lambda mode: self._save(keys.STOP_KEY, mode))
        self.hour_steps = self.banner.add_chip(HourSteps(self._step_hours))
        self.tip = self.banner.add_chip(InfoTip())
        self.tip.set_hint(
            "\n".join(
                t(line)
                for line in (
                    "从主页或领地都能开始，会自己找到采石场和伐木场",
                    "一轮采完等长回来再采，两轮大约隔 10 分钟",
                    "采的时候也能改设置，马上就照新的",
                    "不花任何东西，也不会盖、卖或搬动领地里的东西",
                    "卡住或找不到地方会停下来告诉你原因",
                )
            )
        )
        self.where = self.banner.add_chip(ChipButton("桌面分身", "monitor"))
        self.until = self.banner.add_chip(ChipButton("", "clock"))
        self.round = self.banner.add_chip(ChipButton("", "refresh-cw"))
        self.next = self.banner.add_chip(ChipButton("", "sprout"))
        self.start_box = self.banner.set_start(StartBox("开始采集", self.toggle, self.toggle))
        self.start_button = self.start_box.button

        pick = Card()
        column = vbox(pick, (20, 16, 20, 18), 12)
        column.addWidget(Heading("pickaxe", "要采什么", "点一下就勾选或取消；没盖的地方不用勾"))
        grid = TileGrid(None, min_width=SiteTile.MIN_WIDTH, spacing=12, max_columns=2)
        self.sites = {
            keys.MINE_KEY: SiteTile("pickaxe", keys.MINE_KEY, ORES),
            keys.CHOP_KEY: SiteTile("axe", keys.CHOP_KEY, WOODS),
        }
        for key, tile in self.sites.items():
            tile.clicked.connect(lambda on, key=key: self._save(key, bool(on)))
            grid.addWidget(tile)
        column.addLayout(grid)
        self.body.addWidget(pick)

        got = Card()
        column = vbox(got, (20, 16, 20, 18), 12)
        column.addWidget(Heading("archive", "这次采到"))
        grid = TileGrid(None, min_width=ItemTile.MIN_WIDTH, spacing=8, max_columns=4)
        self.items = {name: ItemTile(name, picture) for name, picture in ORES + WOODS}
        for tile in self.items.values():
            grid.addWidget(tile)
        column.addLayout(grid)
        column.addStretch(1)

        rules = Card()
        column = vbox(rules, (18, 8, 18, 12), 0)
        self.rows: dict[str, SwitchRow] = {}

        def add(key, icon_name, hint, line=True) -> None:
            self.rows[key] = SwitchRow(
                key,
                lambda: bool((self._config() or {}).get(key, False)),
                lambda on: self._save(key, on),
                hint,
                line=line,
                icon_name=icon_name,
            )
            column.addWidget(self.rows[key])

        add(
            keys.GROW_KEY,
            "tree-pine",
            "小树只给树枝，留到下一轮长大再砍，才拿得到坚硬木材",
            line=False,
        )
        self.daily = SwitchRow(
            "一键日常也采一轮",
            self._in_daily,
            self._set_daily,
            "一键日常会进领地采一轮再回主页；和「今天」页的「领地采集」是同一个开关",
            icon_name="calendar-check",
        )
        column.addWidget(self.daily)
        add(keys.HOME_KEY, "house", "停下后从领地回主页")
        add(keys.NOTIFY_KEY, "bell", "自己停下来时（时间到、卡住）发一个通知")
        column.addStretch(1)
        cards, row = hold(StepRow, least=(400, 300), share=(1.3, 1.0), spacing=PAGE_GAP)
        row.addWidget(got)
        row.addWidget(rules)
        self.body.addWidget(cards)
        self.body.addStretch(1)
        start_place.changes.changed.connect(self.refresh_if_shown)
        self.refresh()

    # ---- settings -------------------------------------------------------

    def task(self):
        return data.task_by_class_name(TASK)

    def _config(self):
        return getattr(self.task(), "config", None)

    def _save(self, key: str, value) -> None:
        config = self._config()
        if config is not None and config.get(key) != value:
            config[key] = value
        self.refresh()

    @staticmethod
    def _daily_config():
        return getattr(data.task_by_name(data.DAILY_BATCH), "config", None)

    def _in_daily(self) -> bool:
        from src.tasks.DailyBatchTask import GATHER_CHILD_KEY

        return bool((self._daily_config() or {}).get(GATHER_CHILD_KEY, False))

    def _set_daily(self, on: bool) -> None:
        from src.tasks.DailyBatchTask import GATHER_CHILD_KEY

        config = self._daily_config()
        if config is not None:
            config[GATHER_CHILD_KEY] = bool(on)
        self.refresh()

    def hours(self) -> int:
        return _keys().gather_hours((self._config() or {}).get(_keys().HOURS_KEY))

    def _step_hours(self, by: int) -> None:
        keys = _keys()
        self._save(keys.HOURS_KEY, max(1, min(keys.HOURS_LIMIT, self.hours() + by)))

    # ---- run ------------------------------------------------------------

    def keep_page_on_start(self) -> bool:
        """What it gathered is on this page, so a start stays here."""
        return True

    def remote(self):
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        return remote if remote is not None and remote.name == task.name else None

    def running(self) -> bool:
        task = self.task()
        return task is not None and bool(task.enabled) and data.current_task() is task

    def toggle(self) -> None:
        task = self.task()
        if task is None:
            return
        if self.remote() is not None:
            clone_flow.log_remote_press("stop", "自动采集页")
            clone_flow.remote_control("stop")
        elif self.running():
            actions.stop(task)
        elif self.start_box.in_clone():
            if not data.busy() and not clone_flow.busy_in_clone():
                start_place.start_in_clone(self.window(), task)
        else:
            actions.start(task, self.window(), here=True)
        self.refresh()

    def _show_chip(self, chip: ChipButton, words: str, value) -> None:
        chip.set_text(tf(words, n=value or ""))
        chip.setVisible(bool(value))

    def refresh(self) -> None:
        keys = _keys()
        task, remote, config = self.task(), self.remote(), self._config() or {}
        busy = self.running() or remote is not None
        info = getattr(remote if remote is not None else task, "info", None) or {}
        mode = keys.STOP_HOURS if config.get(keys.STOP_KEY) == keys.STOP_HOURS else keys.STOP_NEVER
        self.stop_at.set_value(mode)
        self.hour_steps.setVisible(mode == keys.STOP_HOURS)
        self.hour_steps.show_hours(self.hours() if busy else None)
        picked = False
        for key, tile in self.sites.items():
            on = bool(config.get(key, True))
            picked = picked or on
            tile.setChecked(on)
        for row in (*self.rows.values(), self.daily):
            row.refresh()
        self.where.setVisible(remote is not None)
        self._show_chip(self.until, "{n} 停", info.get("到几点") if busy else None)
        self._show_chip(self.round, "第 {n} 轮", info.get("第几轮") if busy else None)
        self._show_chip(self.next, "下一轮 {n}", info.get("下一轮") if busy else None)
        gathered = keys.read_items(info.get("这次采到"))
        for name, tile in self.items.items():
            tile.set_count(gathered.get(name, 0))

        self.start_box.set_busy(busy)
        if busy:
            self.banner.set_title("正在采集")
            self.banner.set_number(str(info.get("采到") or 0))
        elif mode == keys.STOP_HOURS:
            self.banner.set_title("小时后停")
            self.banner.set_number(self.hours())
        else:
            self.banner.set_title("采到你按停止")
            self.banner.set_number(None)
        self.start_button.set_label("停止" if busy else "开始采集")
        self.start_button.set_icon_name("square" if busy else "play")
        free = actions.can_start() and not (self.start_box.in_clone() and clone_flow.busy_in_clone())
        self.start_button.setEnabled(task is not None and (busy or (free and picked)))
