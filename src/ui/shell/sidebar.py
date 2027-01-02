"""The left column: the account, the pages with icons, and the game/run status."""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QEvent,
    QObject,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QAbstractButton, QWidget

from src.ui import text_fit
from src.ui.shell import clone_flow, data, icons, motion, theme
from src.ui.shell.safe import guarded
from src.ui.shell.widgets import (
    Bar,
    MiniButton,
    Segmented,
    Separator,
    Spinner,
    StateIcon,
    Text,
    attach_hint,
    hbox,
    t,
    tf,
    vbox,
)
from src.ui.text_fit import text_px

SIDE_WIDTH = 216
ROW_HEIGHT = 40
PILL_CORNER = 11.0
THEME_LABELS = {"light": "淡紫", "dark": "深色"}
THEME_ICONS = {"light": "sun", "dark": "moon"}
# The violet pill slides from row to row and lands with a light bounce
# (Leo 2026-10-27, his reference video: 「落下时带一点轻微回弹」).  It fills
# the row since the 2026-12-22 design; it used to hug the words.
SLIDE_MS = 320
# How far past the target the landing overshoots (ease-out-back; 1.70 is the
# usual "back" curve, this is about half of its overshoot).
SLIDE_BOUNCE = 1.2
# A frame never moves the pill on by more than this: a page that takes a
# moment to draw the first time pauses the slide instead of making it jump
# (Leo 2026-10-27 「感覺會卡頓」: a time-based animation skipped the frames the
# page switch held up).
SLIDE_MAX_STEP_MS = 20
SLIDE_FRAME_MS = 8


def _mix(a: QColor, b: QColor, amount: float) -> QColor:
    """``a`` turning into ``b`` as ``amount`` goes from 0 to 1."""
    if amount <= 0:
        return a
    if amount >= 1:
        return b
    return QColor.fromRgbF(
        a.redF() + (b.redF() - a.redF()) * amount,
        a.greenF() + (b.greenF() - a.greenF()) * amount,
        a.blueF() + (b.blueF() - a.blueF()) * amount,
        a.alphaF() + (b.alphaF() - a.alphaF()) * amount,
    )


def _between(a: QRectF, b: QRectF, amount: float) -> QRectF:
    return QRectF(
        a.x() + (b.x() - a.x()) * amount,
        a.y() + (b.y() - a.y()) * amount,
        a.width() + (b.width() - a.width()) * amount,
        a.height() + (b.height() - a.height()) * amount,
    )


class _Slide(QObject):
    """0 -> 1 over ``SLIDE_MS``, frame by frame, ending in a light bounce
    (a little past 1, then back).

    Off screen it jumps to 1, so the column always opens settled.
    """

    def __init__(self, owner: QWidget, on_change: Callable[[], None]):
        super().__init__(owner)
        self._owner = owner
        self._on_change = on_change
        self._progress = 1.0
        self.value = 1.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(SLIDE_FRAME_MS)
        self._timer.timeout.connect(self._tick)

    def running(self) -> bool:
        return self._timer.isActive()

    def start(self) -> None:
        if not self._owner.isVisible():
            self.finish()
            return
        self._progress = 0.0
        self.value = 0.0
        self._clock.start()
        self._timer.start()
        self._on_change()

    def finish(self) -> None:
        self._timer.stop()
        self._progress = 1.0
        self.value = 1.0
        self._on_change()

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        step = min(self._clock.restart(), SLIDE_MAX_STEP_MS)
        self._progress = min(1.0, self._progress + step / SLIDE_MS)
        rest = self._progress - 1.0
        self.value = 1.0 + (SLIDE_BOUNCE + 1.0) * rest**3 + SLIDE_BOUNCE * rest**2
        if self._progress >= 1.0:
            self._timer.stop()
        self._on_change()


class NavItem(QAbstractButton):
    """Icon + label (+ a small count or mark on the right).

    Selected: white words on a violet pill.  The pill itself is drawn by the Sidebar underneath, so it can slide from
    row to row; the row only blends its icon and label colours by how much of
    the pill sits on it (``_on``), and its text never moves.
    """

    def __init__(self, key: str, label: str, icon_name: str, parent=None):
        super().__init__(parent)
        self.key = key
        self._label = t(label)
        self._icon = icon_name
        self._selected = False
        # 0..1: how much of the sliding pill covers this row right now.
        self._on = 0.0
        self._hover = 0.0
        # The hover shade fades in and out instead of switching on and off.
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._hover_anim.valueChanged.connect(self._set_hover)
        self._badge = ""
        self._badge_kind = ""
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(ROW_HEIGHT)
        self._spin = Spinner(14, self, colour="badge_run_ink")
        self._spin.hide()

    def set_selected(self, selected: bool) -> None:
        if selected != self._selected:
            self._selected = selected
            self.update()

    def set_on(self, amount: float) -> None:
        amount = min(1.0, max(0.0, amount))
        if abs(amount - self._on) > 0.004:
            self._on = amount
            self.update()

    def set_badge(self, text: str, kind: str = "") -> None:
        text = t(text)
        if (text, kind) != (self._badge, self._badge_kind):
            self._badge, self._badge_kind = text, kind
            self._place_spinner()
            self.update()

    def _label_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(text_px(15))
        font.setWeight(theme.body_weight())
        return font

    def pill_width(self) -> float:
        """The pill fills the whole row."""
        return float(self.width())

    def sizeHint(self) -> QSize:
        return QSize(SIDE_WIDTH - 20, ROW_HEIGHT)

    def enterEvent(self, event):
        self._fade_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._fade_hover(0.0)
        super().leaveEvent(event)

    def _fade_hover(self, target: float) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _set_hover(self, value) -> None:
        self._hover = float(value)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_spinner()

    def _badge_font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(13)
        return theme.body_font(font)

    def _badge_rect(self) -> QRectF:
        metrics = QFontMetrics(self._badge_font())
        text_w = metrics.horizontalAdvance(self._badge) if self._badge else 0
        spin_w = 18 if self._badge_kind == "run" else 0
        width = max(22, text_w + spin_w + 14)
        return QRectF(self.width() - 7 - width, (self.height() - 22) / 2, width, 22)

    def _place_spinner(self) -> None:
        running = self._badge_kind == "run"
        self._spin.setVisible(running)
        if running:
            rect = self._badge_rect()
            self._spin.move(round(rect.x() + 4), round(rect.y() + 4))
            self._spin.raise_()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        on = self._on
        # Hovered: the words darken and the icon grows a little (the selected
        # row stays put).
        hover = self._hover * (1.0 - on)
        rest = _mix(theme.color("nav_icon"), theme.color("ink"), hover)
        ink = _mix(rest, theme.color("nav_on_ink"), on)
        side = 18 + 2.5 * hover
        box = QRectF(22 - side / 2, (self.height() - side) / 2, side, side)
        icons.paint(painter, box, self._icon, ink, 1.9)
        font = self._label_font()
        painter.setFont(font)
        painter.setPen(ink)
        room = self.width() - 43 - 10
        if self._badge or self._badge_kind == "run":
            room = self._badge_rect().left() - 43 - 2
        words = QFontMetrics(font).elidedText(self._label, Qt.ElideRight, max(0, int(room)))
        spot = text_fit.lifted(QRectF(43, 0, self.width() - 43, self.height()), font)
        painter.drawText(spot, Qt.AlignVCenter | Qt.AlignLeft, words)
        if not self._badge and self._badge_kind != "run":
            return
        rect = self._badge_rect()
        # Plain words; only 必看 sits on a soft rose ground.
        colour = {"run": "badge_run_ink", "ok": "ok", "must": "badge_must_ink"}
        ink = theme.color(colour.get(self._badge_kind, "badge_ink"))
        if self._badge_kind == "must":
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("badge_must"))
            corner = float(theme.size("corner_small"))
            painter.drawRoundedRect(rect, corner, corner)
        else:
            white = theme.color("nav_on_ink")
            white.setAlphaF(0.85)
            ink = _mix(ink, white, on)
        if self._badge_kind == "ok" and self._badge == "✓":
            icons.paint(
                painter, QRectF(rect.right() - 21, rect.center().y() - 7, 14, 14), "check", ink, 2.8
            )
            return
        painter.setPen(ink)
        painter.setFont(self._badge_font())
        offset = 16 if self._badge_kind == "run" else 0
        spot = text_fit.lifted(rect.adjusted(offset, 0, -7, 0), painter.font())
        painter.drawText(spot, Qt.AlignVCenter | Qt.AlignRight, self._badge)


class UpdateBell(MiniButton):
    """The bell beside the account: a press shows 更新内容.  After an update the
    notes pop up by themselves (``Sidebar.show_update_notes``); until that
    happened (定时启动 opened the tool) it has an orange dot (Leo 2026-12-22
    「就是社交媒體一般的那種通知圖案」).  Not pressed yet, it rings every few
    seconds (「鈴鐺如果沒有點開 還要會左右搖」)."""

    SIZE = 32
    DOT = 4.5  # its radius
    RING_EVERY_MS = 4000
    RING_MS = 1200
    SWINGS = 3.5
    SWING = 20.0  # degrees at the start, dying away

    def __init__(self, on_click: Callable[[], None], parent=None):
        super().__init__("bell", "更新内容", on_click, self.SIZE, "ink2", parent)
        self._dot = motion.Tween(self, self.update, 260, 0.0, QEasingCurve.OutBack)
        self._swing = QVariantAnimation(self)
        self._swing.setDuration(self.RING_MS)
        self._swing.setStartValue(0.0)
        self._swing.setEndValue(1.0)
        self._swing.valueChanged.connect(self._lean_to)
        self._rings = QTimer(self)
        self._rings.setInterval(self.RING_EVERY_MS)
        self._rings.timeout.connect(self.ring)

    def ring(self) -> None:
        if self.isVisible() and not self.window().isMinimized():
            self._swing.start()

    def ringing(self) -> bool:
        return self._rings.isActive()

    def _lean_to(self, share: float) -> None:
        share = float(share)
        self.lean = self.SWING * (1.0 - share) * math.sin(share * self.SWINGS * 2 * math.pi)
        self.update()

    def set_unread(self, unread: bool, version: str = "") -> None:
        self._dot.go(1.0 if unread else 0.0)
        if unread:
            self._rings.start()
        else:
            self._rings.stop()
            self._swing.stop()
            self._lean_to(1.0)
        attach_hint(self, tf("已更新到 {version}", version=version) if unread else t("更新内容"))

    def unread(self) -> bool:
        return self._dot.target > 0

    def paintEvent(self, event):
        super().paintEvent(event)
        shown = float(self._dot.value)
        if shown <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        self.hang(painter)
        painter.setPen(Qt.NoPen)
        # At the bell's upper right, a rim of the ground around it.
        centre = QPointF(self.width() * 0.68, self.height() * 0.30)
        for colour, radius in (("side", self.DOT + 1.5), ("notice", self.DOT)):
            painter.setBrush(theme.color(colour))
            painter.drawEllipse(centre, radius * shown, radius * shown)


class _Items(dict):
    """The rows by page key; a page that moved into another one still finds
    the row it is under now (a tour pointing at 任务设定, say)."""

    def __missing__(self, key):
        home = Sidebar.MOVED.get(key)
        if home is None:
            raise KeyError(key)
        return dict.__getitem__(self, home)

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key) -> bool:
        return dict.__contains__(self, Sidebar.MOVED.get(key, key))


class Sidebar(QWidget):
    """The account, the page list, and the game or run status at the bottom."""

    navigate = Signal(str)
    account_switched = Signal()

    # None = a hairline.  Page keys keep their old names.
    PAGES = (
        # Leo 2026-12-22: 首页 and 任务设定 are one page.
        ("home", "今天", "house"),
        ("report", "报表", "list-checks"),
        None,
        ("trade", "跑商", "coins"),
        ("map", "跑图", "map"),
        # Leo 2026-11-06 推主線: a state, its switch 「放側邊欄」.
        ("story", "推剧情", "scroll-text"),
        # Leo 2026-10-28 「放側邊欄」; 2026-11-08 魔兽追踪者 removed, 塔洛斯 kept.
        ("talos", "塔洛斯教材", "swords"),
        # Leo 2026-12-04: 3.5 周年「特別無限抽抽樂」 redrawn until the wanted result.
        ("gacha", "无限抽抽乐", "roulette"),
        # Leo 2026-12-09 「開發釣魚功能」: cast, wait, the reel minigame, sell.
        ("fishing", "自动钓鱼", "fish"),
        # Leo 2026-12-30 「自动家园采矿砍木头」: the 领地's quarry and forest.
        ("gather", "自动采集", "pickaxe"),
        # YES-BD2 #166, Leo 2026-12-22: craft, enhance and dismantle N gear for powder.
        ("powder", "自动搓粉", "hammer"),
        # Leo 2026-12-25 「自動魂之盤」: buys, places and fights by itself.
        ("soul_wager", "魂之盘", "skull"),
        None,
        # Leo 2026-10-05: the guide sits where new players see it (必看).
        ("guide", "使用说明", "book-open"),
        # Leo 2026-10-09, again 2026-12-22 「回報問題要放回側邊欄」.
        ("problem", "回报问题", "message-circle-warning"),
        ("settings", "设置", "settings"),
    )
    # Pages that live inside another one since 2026-12-22.
    MOVED = {"daily": "home", "clone": "guide", "about": "settings"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("shellSide")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(SIDE_WIDTH)
        layout = vbox(self, (10, 14, 10, 12), 2)
        self._layout = layout

        from src.ui.shell.accounts_ui import AccountChip

        self.account_chip = AccountChip(self.account_switched.emit, self)
        head = hbox(None, (0, 0, 0, 0), 2)
        head.addWidget(self.account_chip, 1)
        self.update_bell = UpdateBell(lambda: self._bell_pressed(), self)
        head.addWidget(self.update_bell, 0, Qt.AlignVCenter)
        layout.addLayout(head)
        self._updates = None
        layout.addSpacing(12)

        self.items: dict[str, NavItem] = _Items()
        self._selected: str | None = None
        self._slide_from: QRectF | None = None
        self._drawn_pill: QRectF | None = None
        self._slide = _Slide(self, self._slide_step)
        for page in self.PAGES:
            if page is None:
                layout.addSpacing(8)
                layout.addWidget(Separator(self))
                layout.addSpacing(8)
                continue
            layout.addWidget(self._item(*page))
        layout.addStretch(1)
        layout.addSpacing(10)
        # 淡紫 / 深色 at the bottom left (Leo 2026-11-10); the new colours
        # open as a circle from the pressed option (motion.switch_theme).
        foot = hbox(None, (0, 0, 0, 0), 6)
        self.footer = _StatusFooter(self)
        foot.addWidget(self.footer, 1)
        self.theme_switch = Segmented(
            THEME_LABELS,
            self._theme_now(),
            self,
            labels=dict.fromkeys(THEME_LABELS, ""),
            icon_names=THEME_ICONS,
            hints=THEME_LABELS,
        )
        self.theme_switch.changed.connect(self._switch_theme)
        foot.addWidget(self.theme_switch)
        layout.addLayout(foot)

        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._map_timer = QTimer(self)
        self._map_timer.setInterval(20000)
        # These run every few seconds for as long as the tool is open; a
        # failure is logged, never allowed to close the window.
        self.refresh = guarded("sidebar refresh", self._refresh_now, self._timer.stop)
        self._refresh_map = guarded(
            "sidebar map badge", self._refresh_map_now, self._map_timer.stop
        )
        self._timer.timeout.connect(self.refresh)
        self._map_timer.timeout.connect(self._refresh_map)
        self.apply_style()
        theme.on_theme_changed(self, self.apply_style)

    # ------------------------------------------------------------ updates

    def show_updates(self, marks) -> None:
        """The bell's dot goes by the last update (:mod:`update_marks`)."""
        self._updates = marks
        if marks is not None:
            self.update_bell.set_unread(marks.unread, marks.version)

    def show_update_notes(self, on_done: Callable[[], None] | None = None) -> bool:
        """更新内容 pops up by itself the first time the tool opens after an
        update (Leo 2026-12-22 「更新內容改成每次更新完跳出好了」); False when
        there is nothing new to tell."""
        marks = self._updates
        if marks is None or not marks.unread or not marks.notes()[1]:
            return False
        self._bell_pressed(on_done)
        return True

    def _bell_pressed(self, on_done: Callable[[], None] | None = None) -> None:
        from src.ui.shell.about_page import NotesDialog

        title, lines = self._updates.notes() if self._updates is not None else ("", [])
        if self._updates is not None:
            self._updates.read()
        self.update_bell.set_unread(False)
        dialog = NotesDialog(title, lines, self.window())
        if on_done is not None:
            dialog.finished.connect(lambda _result: on_done())
        dialog.open()

    @staticmethod
    def _theme_now() -> str:
        """The colours showing now (also when the old 跟随系统 choice picked them)."""
        return "dark" if theme.isDarkTheme() else "light"

    def _switch_theme(self, mode: str) -> None:
        motion.switch_theme(mode, self.theme_switch.button(mode))
        self.theme_switch.set_value(self._theme_now())

    def _item(self, key: str, label: str, icon_name: str) -> NavItem:
        item = NavItem(key, label, icon_name, self)
        item.clicked.connect(lambda *_a, k=key: self.navigate.emit(k))
        item.installEventFilter(self)
        self.items[key] = item
        return item

    def apply_style(self) -> None:
        self.setStyleSheet(theme.style_sheet())
        self.theme_switch.set_value(self._theme_now())
        for item in self.items.values():
            item.update()
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        self._paint_pill(painter)

    def select(self, key: str | None) -> None:
        # The pill leaves from wherever it is drawn now, so a quick second
        # click turns it around mid-way instead of jumping back.
        key = self.MOVED.get(key, key)
        current = self._pill_rect()
        self._selected = key if key in self.items else None
        for item_key, item in self.items.items():
            item.set_selected(item_key == key)
        if current is None or self._selected is None:
            self._slide_from = None
            self._slide.finish()
            return
        self._slide_from = current
        self._slide.start()

    def _target_rect(self) -> QRectF | None:
        item = self.items.get(self._selected) if self._selected else None
        if item is None or item.isHidden():
            return None
        row = QRectF(item.geometry())
        return QRectF(row.x(), row.y(), item.pill_width(), row.height()).adjusted(
            0.5, 0.5, -0.5, -0.5
        )

    def _pill_rect(self) -> QRectF | None:
        """Where the selected shade is drawn this frame.  It always ends on
        the row's live place, so a resize mid-way or after needs no fix-up."""
        target = self._target_rect()
        if target is None:
            return None
        start, amount = self._slide_from, float(self._slide.value)
        if start is None or amount >= 1.0:
            return target
        return _between(start, target, amount)

    def _slide_step(self) -> None:
        rect = self._pill_rect()
        # Only the column strip the pill crosses is drawn again (4K stays
        # smooth); each row the pill touches blends its colours by overlap.
        dirty = rect if rect is not None else QRectF()
        if self._drawn_pill is not None:
            dirty = dirty.united(self._drawn_pill)
        self._drawn_pill = rect
        for item in self.items.values():
            if rect is None:
                item.set_on(0.0)
                continue
            box = QRectF(item.geometry()).adjusted(0.5, 0.5, -0.5, -0.5)
            overlap = min(box.bottom(), rect.bottom()) - max(box.top(), rect.top())
            item.set_on(overlap / box.height() if box.height() > 0 else 0.0)
        if not dirty.isEmpty():
            self.update(dirty.adjusted(-2, -2, 2, 2).toAlignedRect())

    def eventFilter(self, watched, event):
        # The bottom rows move with the window height: the pill is drawn on
        # the row's live place, and the colours follow it here.
        if event.type() in (QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Hide):
            self._slide_step()
        return False

    def _paint_pill(self, painter: QPainter) -> None:
        rect = self._pill_rect()
        if rect is None:
            return
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("nav_on"))
        painter.drawRoundedRect(rect, PILL_CORNER, PILL_CORNER)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self._refresh_map()
        self._timer.start()
        self._map_timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        self._map_timer.stop()
        super().hideEvent(event)

    def _refresh_now(self) -> None:
        self._refresh_badges()
        self.footer.refresh()

    def _refresh_badges(self) -> None:
        report, current = clone_flow.active_run()
        for key, batch_name in (("home", data.DAILY_BATCH),):
            batch = data.task_by_name(batch_name)
            children = [child for child in data.batch_cards(batch) if child.included]
            done = sum(1 for child in children if data.child_done(child))
            running = report is not None and report.get("label") == batch_name
            if running:
                rows = report.get("rows") or []
                finished = sum(1 for row in rows if row.get("state") in ("done", "skip", "fail"))
                self.items[key].set_badge(f"{finished}/{len(rows)}", "run")
            elif children:
                self.items[key].set_badge(
                    f"{done}/{len(children)}", "ok" if done == len(children) else ""
                )
            else:
                self.items[key].set_badge("")
        trade = data.task_by_name("每日跑商")
        trade_running = (
            current is trade
            and trade is not None
            or (report is not None and report.get("current") == "跑商")
        )
        if trade_running:
            self.items["trade"].set_badge("", "run")
        elif data.done_today("每日跑商"):
            self.items["trade"].set_badge("✓", "ok")
        else:
            self.items["trade"].set_badge("未跑")
        map_task = data.task_by_name("每周跑图")
        map_running = (
            current is map_task
            and map_task is not None
            or (report is not None and report.get("current") == "每周跑图")
        )
        if map_running:
            self.items["map"].set_badge("", "run")
        elif self._map_badge:
            from src.utils import accounts

            if self._map_badge_account != accounts.current_id():
                # Another account was picked: its own 跑图 count, not the last one's.
                self._refresh_map_now()
            self.items["map"].set_badge(*self._map_badge)

    _map_badge: tuple[str, str] | None = None
    _map_badge_account = ""

    def _refresh_map_now(self) -> None:
        from src.utils import accounts

        self._map_badge_account = accounts.current_id()
        progress = data.map_progress()
        if progress is None or not progress.cards:
            self._map_badge = ("", "")
            return
        done, total = progress.cards_done, len(progress.cards)
        self._map_badge = (f"{done}/{total}", "ok" if done == total else "")


class _StatusFooter(QWidget):
    """One line at the bottom: the game's connection, or the run going on with
    a thin bar.  The rest (window size, the task at work) is its hover note."""

    def __init__(self, parent=None):
        super().__init__(parent)
        column = vbox(self, (10, 4, 0, 4), 5)
        top = hbox(None, (0, 0, 0, 0), 8)
        self.dot = StateIcon("off", 12)
        self.spin = Spinner(13)
        self.spin.hide()
        self.headline = Text("", "sub", elide=True)
        top.addWidget(self.dot)
        top.addWidget(self.spin)
        top.addWidget(self.headline, 1)
        column.addLayout(top)
        self.bar = Bar(height=4)
        self.bar.hide()
        column.addWidget(self.bar)
        self.on_click: Callable[[], None] | None = None

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and callable(self.on_click):
            self.on_click()
        super().mouseReleaseEvent(event)

    def _note(self, *lines: str) -> None:
        text = "\n".join(t(line) for line in lines if line)
        if text != getattr(self, "_shown_note", None):
            self._shown_note = text
            attach_hint(self, text)

    def refresh(self) -> None:
        report, current = clone_flow.active_run()
        if report is not None and report.get("rows"):
            rows = report["rows"]
            finished = sum(1 for row in rows if row.get("state") in ("done", "skip", "fail"))
            paused = bool(getattr(current, "paused", False))
            self._running("已暂停" if paused else "正在跑")
            self.bar.show()
            self.bar.set_value(finished / max(1, len(rows)), "run_bar")
            name = next(
                (row.get("name") for row in rows if row.get("key") == report.get("current")), ""
            )
            self._note(
                name or report.get("label") or "",
                tf("完成 {done} / {total} 项", done=finished, total=len(rows)),
            )
            return
        if current is not None:
            paused = bool(getattr(current, "paused", False))
            self._running("已暂停" if paused else "正在跑")
            self.bar.hide()
            self._note(data.tr(str(getattr(current, "name", ""))))
            return
        self.spin.hide()
        self.dot.show()
        self.bar.hide()
        window = data.game_window()
        if window["connected"]:
            self.dot.set_state("done")
            self.headline.set_text("已连接游戏")
            self._note(window["title"] or "BrownDust II", window["size"])
        elif clone_flow.game_in_clone():
            self.dot.set_state("done")
            self.headline.set_text("已连接游戏")
            self._note("桌面分身")
        else:
            self.dot.set_state("off")
            self.headline.set_text("未连接游戏")
            self._note("开始时会自动连接")

    def _running(self, text: str) -> None:
        self.dot.hide()
        self.spin.show()
        self.headline.set_text(text)
