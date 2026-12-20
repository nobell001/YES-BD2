"""The left column: app name, the pages with icons, and the game/run status."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QElapsedTimer,
    QEvent,
    QObject,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QSizePolicy, QWidget

from src.ui.shell import clone_flow, data, icons, motion, theme
from src.ui.shell.safe import guarded
from src.ui.shell.widgets import (
    Bar,
    Segmented,
    Spinner,
    StateIcon,
    Text,
    draw_fitted,
    hbox,
    t,
    tf,
    vbox,
)

ICON_FILE = Path(__file__).resolve().parents[3] / "icons" / "icon.png"
SIDE_WIDTH = 204
THEME_LABELS = {"light": "淡紫", "dark": "深色"}
# The selected shade slides from row to row and lands with a light bounce,
# hugging the row's icon and words (Leo 2026-10-27, his reference video:
# 「宽度也跟着文字长度调整」「落下时带一点轻微回弹」).
SLIDE_MS = 320
# How far past the target the landing overshoots (ease-out-back; 1.70 is the
# usual "back" curve, this is about half of its overshoot).
SLIDE_BOUNCE = 1.2
# Room after the words inside the shade.
PILL_TAIL = 14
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
    """Icon + label (+ a small badge on the right).

    Selected: a soft violet pill in 淡紫, a quiet card with a blue icon in 深色.
    The pill itself is drawn by the Sidebar underneath, so it can slide from
    row to row; the row only blends its icon and label colours by how much of
    the pill sits on it (``_on``), and its text never moves.
    """

    def __init__(self, key: str, label: str, icon_name: str, parent=None, strong=False):
        super().__init__(parent)
        self.key = key
        self._label = t(label)
        self._strong = strong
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
        self.setFixedHeight(36)
        self._spin = Spinner(12, self, colour="badge_run_ink")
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
        font.setPixelSize(13)
        # Selected / strong rows stand out by colour, not bold (theme.strong).
        font.setWeight(theme.body_weight())
        return font

    def pill_width(self) -> float:
        """The shade hugs the icon and the words, not the whole row."""
        words = QFontMetrics(self._label_font()).horizontalAdvance(self._label)
        return min(float(self.width()), 40 + words + PILL_TAIL)

    def sizeHint(self) -> QSize:
        return QSize(SIDE_WIDTH - 24, 36)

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
        font.setPixelSize(11)
        return theme.strong(font)

    def _badge_rect(self) -> QRectF:
        metrics = QFontMetrics(self._badge_font())
        text_w = metrics.horizontalAdvance(self._badge) if self._badge else 0
        spin_w = 14 if self._badge_kind == "run" else 0
        width = max(20, text_w + spin_w + 12)
        return QRectF(self.width() - 8 - width, (self.height() - 18) / 2, width, 18)

    def _place_spinner(self) -> None:
        running = self._badge_kind == "run"
        self._spin.setVisible(running)
        if running:
            rect = self._badge_rect()
            self._spin.move(round(rect.x() + 5), round(rect.y() + 3))
            self._spin.raise_()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        round_icons = theme.shape("round_icons")
        # 淡紫: a pill, and the icon sits in a circle (filled when selected).
        corner = box.height() / 2 if round_icons else theme.radius()
        on = self._on
        # The hover shade fades out where the sliding pill already sits.
        hover = self._hover * (1.0 - on)
        if hover > 0:
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("ink", 0.05 * hover))
            shade = QRectF(box.x(), box.y(), self.pill_width() - 1.0, box.height())
            painter.drawRoundedRect(shade, corner, corner)
        fg = _mix(theme.color("ink"), theme.color("nav_on_ink"), on)
        icon = _mix(theme.color("nav_icon"), theme.color("nav_on_icon"), on)
        # Hovered: the icon grows a little (selected ones stay put).
        grow = hover
        if round_icons:
            side = 28 + 1.5 * grow
            circle = QRectF(18 - side / 2, (self.height() - side) / 2, side, side)
            ring = theme.color("ring")
            ring.setAlphaF(ring.alphaF() * (1.0 - on))
            painter.setPen(QPen(ring, 1.2) if on < 1 else Qt.NoPen)
            painter.setBrush(_mix(theme.color("card"), theme.color("nav_on_circle"), on))
            painter.drawEllipse(circle.adjusted(0.6, 0.6, -0.6, -0.6))
            pad = 6.5 - 0.5 * grow
            icons.paint(painter, circle.adjusted(pad, pad, -pad, -pad), self._icon, icon, 1.9)
        else:
            side = 18 + 2.5 * grow
            icons.paint(
                painter,
                QRectF(21 - side / 2, (self.height() - side) / 2, side, side),
                self._icon,
                icon,
                1.9,
            )
        painter.setFont(self._label_font())
        painter.setPen(fg)
        text_rect = QRectF(40, 0, self.width() - 48, self.height())
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self._label)
        if not self._badge and self._badge_kind != "run":
            return
        rect = self._badge_rect()
        # Counts sit in small soft chips, as in the draft.
        if self._badge_kind == "run":
            bg, ink = theme.color("badge_run"), theme.color("badge_run_ink")
        elif self._badge_kind == "ok":
            bg, ink = theme.color("badge_ok"), theme.color("ok")
        elif self._badge_kind == "must":
            bg, ink = theme.color("badge_must"), theme.color("badge_must_ink")
        elif self._on >= 0.5:
            bg, ink = theme.color("badge_on"), theme.color("badge_on_ink")
        else:
            bg, ink = theme.color("badge"), theme.color("badge_ink")
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, theme.corner(4, 9), theme.corner(4, 9))
        if self._badge_kind == "ok" and self._badge == "✓":
            icons.paint(
                painter, QRectF(rect.center().x() - 6, rect.y() + 3, 12, 12), "check", ink, 2.8
            )
            return
        painter.setPen(ink)
        painter.setFont(self._badge_font())
        offset = 14 if self._badge_kind == "run" else 0
        painter.drawText(rect.adjusted(offset, 0, 0, 0), Qt.AlignCenter, self._badge)


class Sidebar(QWidget):
    """Brand, page list, 设置/关于 and the game or run status at the bottom."""

    navigate = Signal(str)

    PAGES = (
        ("home", "首页", "house"),
        ("report", "今日报表", "list-checks"),
        # Leo 2026-10-09: 任务设定 (the 周常 are in it too).
        ("daily", "任务设定", "calendar-check"),
        ("trade", "跑商", "coins"),
        ("map", "跑图", "map"),
        # Leo 2026-11-06 推主线: a state, its switch 「放側邊欄」.
        ("story", "推剧情", "scroll-text"),
        # Leo 2026-10-28 「放側邊欄」; 2026-11-08 魔兽追踪者 removed, 塔洛斯 kept.
        ("talos", "塔洛斯教材", "swords"),
        # Leo 2026-12-04: 3.5 周年「特別無限抽抽樂」 redrawn until the wanted result.
        ("gacha", "无限抽抽乐", "roulette"),
        # Leo 2026-12-09 「開發釣魚功能」: cast, wait, the reel minigame, sell.
        ("fishing", "自动钓鱼", "fish"),
    )
    BOTTOM = (
        # Leo (2026-10-05): the guide sits where new players see it; 2026-10-22
        # first of these, in bold.
        ("guide", "使用说明", "book-open"),
        # Leo 2026-10-09: players send what went wrong from here, always in reach.
        ("problem", "回报问题", "message-circle-warning"),
        # Leo 2026-10-14: 桌面分身 gets its own guide (setup and fixes).
        ("clone", "桌面分身", "monitor"),
        ("settings", "设置", "settings"),
        ("about", "关于", "info"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("shellSide")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(SIDE_WIDTH)
        layout = vbox(self, (12, 14, 12, 12), 2)
        self._layout = layout

        brand = QWidget(self)
        brand_row = hbox(brand, (6, 0, 0, 0), 10)
        logo = QWidget(brand)
        logo.setFixedSize(30, 30)
        self._logo_pixmap = QPixmap(str(ICON_FILE)) if ICON_FILE.exists() else QPixmap()
        logo.paintEvent = lambda _e, w=logo: self._paint_logo(w)
        brand_row.addWidget(logo)
        names = vbox(None, (0, 0, 0, 0), 0)
        names.addWidget(Text("YES-BD2", "h3"))
        names.addWidget(Text("BD2 自动日常", "muted"))
        brand_row.addLayout(names, 1)
        brand.setFixedHeight(46)
        layout.addWidget(brand)
        layout.addSpacing(14)

        self.items: dict[str, NavItem] = {}
        self._selected: str | None = None
        self._slide_from: QRectF | None = None
        self._drawn_pill: QRectF | None = None
        self._slide = _Slide(self, self._slide_step)
        for key, label, icon_name in self.PAGES:
            layout.addWidget(self._item(key, label, icon_name))
        layout.addStretch(1)
        for key, label, icon_name in self.BOTTOM:
            layout.addWidget(self._item(key, label, icon_name))
        layout.addSpacing(8)
        # 淡紫 / 深色, moved here from 设置 (Leo 2026-11-10); the new colours
        # open as a circle from the pressed option (motion.switch_theme).
        self.theme_switch = Segmented(THEME_LABELS, self._theme_now(), self, labels=THEME_LABELS)
        self.theme_switch.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.theme_switch.changed.connect(self._switch_theme)
        layout.addWidget(self.theme_switch)
        layout.addSpacing(10)
        self.footer = _StatusFooter(self)
        layout.addWidget(self.footer)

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

    @staticmethod
    def _theme_now() -> str:
        """The colours showing now (also when the old 跟随系统 choice picked them)."""
        return "dark" if theme.isDarkTheme() else "light"

    def _switch_theme(self, mode: str) -> None:
        motion.switch_theme(mode, self.theme_switch.button(mode))
        self.theme_switch.set_value(self._theme_now())

    def _item(self, key: str, label: str, icon_name: str) -> NavItem:
        # Leo 2026-10-09: 使用说明 bolder (2026-10-22 bold), always marked 必看.
        item = NavItem(key, label, icon_name, self, strong=key == "guide")
        item.clicked.connect(lambda *_a, k=key: self.navigate.emit(k))
        item.installEventFilter(self)
        self.items[key] = item
        return item

    def _paint_logo(self, widget: QWidget) -> None:
        painter = QPainter(widget)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self._logo_pixmap.isNull():
            draw_fitted(
                painter, QRectF(widget.rect()), self._logo_pixmap, widget.devicePixelRatioF()
            )

    def apply_style(self) -> None:
        self.setStyleSheet(theme.style_sheet())
        self.theme_switch.set_value(self._theme_now())
        # 淡紫 draws the column as a rounded panel set in from the window edge.
        inset = int(theme.shape("side_inset"))
        self.setFixedWidth(SIDE_WIDTH + 2 * inset)
        self._layout.setContentsMargins(12 + inset, 14 + inset, 12 + inset, 12 + inset)
        for item in self.items.values():
            item.update()
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        inset = theme.shape("side_inset")
        if inset:
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("side"))
            panel = QRectF(self.rect()).adjusted(inset, inset, -inset / 2, -inset)
            painter.drawRoundedRect(panel, 22, 22)
        self._paint_pill(painter)

    def select(self, key: str | None) -> None:
        # The pill leaves from wherever it is drawn now, so a quick second
        # click turns it around mid-way instead of jumping back.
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
        corner = rect.height() / 2 if theme.shape("round_icons") else theme.radius()
        painter.setPen(QPen(theme.color("nav_on_line"), 1))
        painter.setBrush(theme.color("nav_on"))
        painter.drawRoundedRect(rect, corner, corner)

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
        for key, batch_name in (("daily", data.DAILY_BATCH),):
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


class _StatusFooter(QFrame):
    """Game connection when idle; what is running (n/m, a thin bar) during a run."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("box", True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = vbox(self, (12, 10, 12, 10), 3)
        top = hbox(None, (0, 0, 0, 0), 7)
        self.dot = StateIcon("off", 12)
        self.spin = Spinner(13)
        self.spin.hide()
        self.headline = Text("", "h3", elide=True)
        top.addWidget(self.dot)
        top.addWidget(self.spin)
        top.addWidget(self.headline, 1)
        layout.addLayout(top)
        self.bar = Bar(height=4)
        self.bar.hide()
        layout.addWidget(self.bar)
        self.line1 = Text("", "muted", elide=True)
        self.line2 = Text("", "muted", elide=True)
        layout.addWidget(self.line1)
        layout.addWidget(self.line2)
        self.on_click: Callable[[], None] | None = None

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and callable(self.on_click):
            self.on_click()
        super().mouseReleaseEvent(event)

    def refresh(self) -> None:
        report, current = clone_flow.active_run()
        if report is not None and report.get("rows"):
            rows = report["rows"]
            finished = sum(1 for row in rows if row.get("state") in ("done", "skip", "fail"))
            paused = bool(getattr(current, "paused", False))
            self._running("已暂停" if paused else "正在跑")
            self.bar.set_value(finished / max(1, len(rows)), "run_bar")
            name = next(
                (row.get("name") for row in rows if row.get("key") == report.get("current")), ""
            )
            self.line1.set_text(name or report.get("label") or "")
            self.line2.set_text(tf("完成 {done} / {total} 项", done=finished, total=len(rows)))
            self.line2.show()
            return
        if current is not None:
            paused = bool(getattr(current, "paused", False))
            self._running("已暂停" if paused else "正在跑")
            self.bar.hide()
            self.line1.set_text(data.tr(str(getattr(current, "name", ""))))
            self.line2.hide()
            return
        self.spin.hide()
        self.dot.show()
        self.bar.hide()
        window = data.game_window()
        if window["connected"]:
            self.dot.set_state("done")
            self.headline.set_text("已连接游戏")
            self.line1.set_text(window["title"] or "BrownDust II")
            self.line2.set_text(window["size"])
            self.line2.setVisible(bool(window["size"]))
        else:
            self.dot.set_state("off")
            self.headline.set_text("未连接游戏")
            self.line1.set_text("开始时会自动连接")
            self.line2.hide()

    def _running(self, text: str) -> None:
        self.dot.hide()
        self.spin.show()
        self.headline.set_text(text)
        self.bar.show()
