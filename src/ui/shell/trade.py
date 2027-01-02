"""跑商: 买, 做料理 and 卖 (with the sale calendar) on one screen."""

from __future__ import annotations

import calendar as month_calendar
from datetime import date

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from src.tasks.map_trade.trade_place import (
    PLACE_CHAPTER1,
    PLACE_SQUARE,
    TRADE_PLACE_KEY,
    TRADE_PLACES,
    trade_place,
)
from src.ui import text_fit
from src.ui.shell import actions, data, motion, start_place, theme
from src.ui.shell.floating import Floating
from src.ui.shell.hero import LOW, Hero, StartBox
from src.ui.shell.page import PAGE_GAP, Page, pill
from src.ui.shell.run_chips import BatchChip, StateChip
from src.ui.shell.trade_assets import AssetBlock, BalancedFlow, KeepBox, StepRow, ZeroNote, hold
from src.ui.shell.trade_favorites import FavoritesRow, FavoritesWindow, Shelf
from src.ui.shell.widgets import (
    Button,
    Card,
    CheckBox,
    Heading,
    IconLabel,
    InfoTip,
    LeadIcon,
    NameLabel,
    OptionRow,
    Picture,
    Segmented,
    Separator,
    Slider,
    Text,
    Toggle,
    attach_hint,
    clear_layout,
    draw_fitted,
    grey_image,
    hbox,
    mix,
    t,
    tf,
    vbox,
)

TASK_NAME = "每日跑商"
BARGAIN_TASK = "循环砍价"
BATCH_KEY = "跑商"
LAST_DISH = "街头烤鸡肉串"
EXTRA_DISHES_KEY = "额外料理"

# Behind the ⓘ beside each step's name.
BUY_HINT = ("先在游戏里把要买的商品加入收藏", "工具只买「收藏」里的商品")
COOK_HINT = (
    # Leo 2026-11-10 「料理有一次做10000個的上限 要注意這點」.
    "一道料理一次最多做 10000 个，材料还够会接着再做",
    "额外料理排在最后，不想做的点一下就取消",
    "同一区照点选的先后做，取消再点就排到最后",
)
SELL_HINT = ("只卖当天勾选的商品：点出售日历里的一天，再点商品就能改",)


class DishTile(QWidget):
    """A dish picture; picked ones carry their cooking order, others are grey."""

    clicked = Signal()

    def __init__(self, name: str, size: int = 44, parent=None):
        super().__init__(parent)
        self.name = name
        self._pixmap = QPixmap(data.dish_picture(name) or "")
        self._grey = QPixmap()
        self._picked = False
        self._label = ""
        self._on = motion.Tween(self, self.update, 160, 0.0)
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        attach_hint(self, t(name))
        self._hover = motion.HoverFade(self, self.update)

    def set_state(self, picked: bool, label: str) -> None:
        if (picked, label) != (self._picked, self._label):
            if picked != self._picked:
                self._on.go(1.0 if picked else 0.0, animate=self.isVisible())
            self._picked, self._label = picked, label
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        shape = QPainterPath()
        shape.addRoundedRect(rect, 7, 7)
        painter.setClipPath(shape)
        painter.fillRect(rect, theme.color("inset"))
        if self._pixmap.isNull():
            return
        on = float(self._on.value)
        faint = 0.6 if self.isEnabled() else 0.35
        # Hovered: the picture grows a little inside its frame.
        grow = 1.5 * self._hover.value
        inner = rect.adjusted(-grow, -grow, grow, grow)
        ratio = self.devicePixelRatioF()
        if on < 1.0:
            if self._grey.isNull():
                self._grey = QPixmap.fromImage(grey_image(self._pixmap.toImage()))
            painter.setOpacity((1.0 - on) * (faint + 0.25 * self._hover.value))
            draw_fitted(painter, inner, self._grey, ratio)
        if on > 0.0:
            painter.setOpacity(on * (1.0 if self.isEnabled() else 0.4))
            draw_fitted(painter, inner, self._pixmap, ratio)
        if not (self._picked and self._label):
            return
        font = theme.strong(QFont(self.font()))
        font.setPixelSize(12)
        painter.setFont(font)
        width = max(19, 9 + painter.fontMetrics().horizontalAdvance(self._label))
        badge = QRectF(rect.right() - width, rect.bottom() - 18, width, 18)
        corner = QPainterPath()
        corner.addRoundedRect(badge.adjusted(0, 0, 8, 8), 6, 6)
        painter.fillPath(corner, theme.color("dish_badge"))
        painter.setPen(theme.color("dish_badge_ink"))
        text_fit.draw(painter, badge, Qt.AlignCenter, self._label)


class StickerButton(QWidget):
    """循环砍价's picture in the 买 card, a button.

    Leo 2026-10-11: hovered, her eye glints red; the mouse gone, the picture
    is as it was.
    """

    clicked = Signal()
    # Her visible (closed) eye in the sticker, as a share of its side.
    EYE = (0.51, 0.515)  # on the closed eyelid (Leo: start lower)

    def __init__(self, path: str, size: int = 96, parent=None, hover_source: QWidget | None = None):
        super().__init__(parent)
        self._pixmap = QPixmap(path)
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        # The glint follows the whole 循环砍价 row when it sits in one.
        self._hover = motion.HoverFade(hover_source or self, self.update)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        self.update()

    def paintEvent(self, _event):
        # Only the sticker, no frame behind it (Leo 2026-10-11: 「去背乾淨」).
        if self._pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(1.0 if self.isEnabled() else 0.4)
        inner = QRectF(self.rect())
        draw_fitted(painter, inner, self._pixmap, self.devicePixelRatioF())
        glow = self._hover.value if self.isEnabled() else 0.0
        if glow > 0.01:
            self._paint_glint(painter, inner, glow)

    def _paint_glint(self, painter: QPainter, inner: QRectF, glow: float) -> None:
        """A red glint and beam: stronger than a glint, short of scary (Leo 2026-10-11)."""
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QRadialGradient

        eye = QPointF(
            inner.x() + inner.width() * self.EYE[0], inner.y() + inner.height() * self.EYE[1]
        )
        side = inner.width()
        painter.save()
        end = QPointF(eye.x() + side * 0.45, eye.y() + side * 0.12)
        for width, alpha in ((side * 0.09, 70), (side * 0.04, 170), (side * 0.014, 255)):
            pen = QPen(QColor(255, 60, 70, int(alpha * glow)), width)
            pen.setCapStyle(Qt.RoundCap)
            painter.setPen(pen)
            painter.drawLine(eye, end)
        radius = side * 0.13
        gradient = QRadialGradient(eye, radius)
        gradient.setColorAt(0.0, QColor(255, 245, 245, int(255 * glow)))
        gradient.setColorAt(0.3, QColor(255, 50, 60, int(210 * glow)))
        gradient.setColorAt(1.0, QColor(255, 50, 60, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(eye, radius, radius)
        painter.restore()


class BargainRow(Shelf):
    """循环砍价 inside the 买 card: the merchant sticker, the name and what it
    does.  Hovered, her eye glints red (Leo 2026-10-11)."""

    def __init__(self, sticker: str, parent=None):
        holder = QWidget()
        holder.setFixedWidth(56)
        middle = hbox(holder)
        super().__init__(
            holder, "循环砍价", "练砍价技能", IconLabel("chevron-right", 16, "ink2"), parent
        )
        self.sticker = StickerButton(sticker, 52, hover_source=self)
        self.sticker.setAttribute(Qt.WA_TransparentForMouseEvents)
        middle.addWidget(self.sticker, 0, Qt.AlignCenter)


class ItemIcon(QWidget):
    """A sale item's picture; faint while it stays in the bag."""

    def __init__(self, name: str, size: int = 28, parent=None):
        super().__init__(parent)
        self._pixmap = QPixmap(data.item_picture(name) or "")
        self._on = motion.Tween(self, self.update, 160, 1.0)
        self.setFixedSize(size, size)

    def set_off(self, off: bool) -> None:
        self._on.go(0.0 if off else 1.0, animate=self.isVisible())

    def paintEvent(self, _event):
        if self._pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(0.35 + 0.65 * float(self._on.value))
        draw_fitted(painter, QRectF(self.rect()), self._pixmap, self.devicePixelRatioF())


class SaleItem(QWidget):
    """One of a day's goods: picture, name, what stays in the bag, and a tick.
    A press anywhere on it turns the tick (a player, 2026-12-10: the 卖 card
    showed what sells but could not change it)."""

    def __init__(self, name: str, note: str = "", tone: str = "", gap: int = 9, parent=None):
        super().__init__(parent)
        self.name = name
        row = hbox(self, (2, 0, 2, 0), gap)
        self.icon = ItemIcon(name)
        row.addWidget(self.icon)
        words = vbox(None, (0, 0, 0, 0), 0)
        words.addStretch(1)
        label = NameLabel("h3")
        label.set_name(t(name))
        label.setMinimumWidth(24)
        words.addWidget(label)
        self.note = Text(note, "muted", elide=True)
        if tone:
            self.note.setProperty("tone", tone)
        self.note.setVisible(bool(note))
        words.addWidget(self.note)
        words.addStretch(1)
        row.addLayout(words, 1)
        self.check: CheckBox | None = None
        self.setFixedHeight(35)
        attach_hint(self, t(name))

    def add_check(self, on: bool, enabled: bool) -> CheckBox:
        self.check = CheckBox("", on)
        self.check.setEnabled(enabled)
        self.check.toggled.connect(lambda ticked: self.icon.set_off(not ticked))
        self.icon.set_off(not on)
        self.layout().addWidget(self.check)
        if enabled:
            self.setCursor(Qt.PointingHandCursor)
        return self.check

    def set_ticked(self, on: bool) -> None:
        self.check.set_checked_quietly(on)
        self.icon.set_off(not on)

    def mouseReleaseEvent(self, event):
        pressed = event.button() == Qt.LeftButton and self.rect().contains(
            event.position().toPoint()
        )
        if pressed and self.check is not None and self.check.isEnabled():
            self.check.click()
        super().mouseReleaseEvent(event)


class DayCell(QWidget):
    """One calendar day: the date and up to three item icons (+N)."""

    clicked = Signal(int)
    ICON = 18
    STEP = 17

    def __init__(self, day: int, items: list[str], height: int = 56, parent=None):
        super().__init__(parent)
        self.day = day
        self.items = items
        self._pixmaps = [QPixmap(data.item_picture(name) or "") for name in items[:4]]
        self._today = False
        self._past = False
        self._off = 0
        self._pick = motion.Tween(self, self.update, 160, 0.0)
        self._hover = motion.HoverFade(self, self.update)
        self.setMinimumWidth(48)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(height)
        self.setCursor(Qt.PointingHandCursor if items else Qt.ArrowCursor)
        if items:
            attach_hint(self, t("、").join(t(item) for item in items))

    def set_state(self, today: bool, picked: bool, unticked: int, past: bool = False) -> None:
        self._pick.go(1.0 if picked and not today else 0.0, animate=self.isVisible())
        if (today, unticked, past) != (self._today, self._off, self._past):
            self._today, self._off, self._past = today, unticked, past
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.items:
            self.clicked.emit(self.day)
        super().mouseReleaseEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(self.rect())
        corner = float(theme.shape("button"))
        pick = float(self._pick.value)
        hover = float(self._hover.value) if self.items else 0.0
        faint = 0.55 if self._past and not self._today else 1.0
        faint += (1.0 - faint) * max(pick, hover)
        if self.items or self._today:
            painter.setPen(Qt.NoPen)
            ground = mix(theme.color("inset"), theme.color("row_on"), max(pick, 0.6 * hover))
            painter.setBrush(theme.color("primary") if self._today else ground)
            painter.drawRoundedRect(rect, corner, corner)
        if pick > 0.0:
            painter.setPen(QPen(theme.color("pick", pick), 1.6))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), corner, corner)
        painter.setOpacity(faint)
        font = theme.body_font(self.font())
        font.setPixelSize(13)
        painter.setFont(font)
        ink = theme.color("on_primary" if self._today else "ink")
        painter.setPen(ink)
        icon, step = self.ICON, self.STEP
        # The date over its icons, both in the middle of the cell.
        tall = 17 + (2 + icon if self.items else 0)
        top = (self.height() - tall) / 2
        text_fit.draw(painter, QRectF(0, top, self.width(), 17), Qt.AlignCenter, str(self.day))
        y = top + 19
        # As many icons as the cell is wide (at most 4); "+N" takes one slot.
        fit = min(4, max(1, int((self.width() - 7) // step)))
        shown = self._pixmaps[: len(self.items) if len(self.items) <= fit else max(1, fit - 1)]
        more = f"+{len(self.items) - len(shown)}" if len(self.items) > len(shown) else ""
        font.setPixelSize(12)
        wide = (len(shown) - 1) * step + icon if shown else 0
        if more:
            wide += 2 + QFontMetrics(font).horizontalAdvance(more)
        x = (self.width() - wide) / 2
        for pixmap in shown:
            if not pixmap.isNull():
                draw_fitted(painter, QRectF(x, y, icon, icon), pixmap, self.devicePixelRatioF())
            x += step
        if more:
            painter.setPen(ink)
            painter.setFont(font)
            spot = text_fit.lifted(QRectF(x + icon - step + 2, y, 24, icon), font)
            painter.drawText(spot, Qt.AlignLeft | Qt.AlignVCenter, more)
        if self._off:
            # Something of this day is unticked: it stays in the bag.
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("on_primary" if self._today else "warn"))
            painter.drawEllipse(QRectF(self.width() - 13, 8, 6, 6))


class SalePanel(QWidget):
    """What stands right of the calendar, a hairline between them."""

    def paintEvent(self, _event):
        if self.x() > 0:  # not when it went under the calendar
            QPainter(self).fillRect(QRectF(0, 0, 1, self.height()), theme.color("line2"))


class BargainDialog(Floating):
    """How many times 循环砍价 goes round (Leo 2026-10-11)."""

    PANEL_WIDTH = 440

    def __init__(self, parent: QWidget | None, loops: int, most: int, stop_hint: str):
        super().__init__(parent)
        head = hbox(None, (0, 0, 0, 0), 14)
        head.addWidget(StickerButton(data.bargain_picture(), 60, hover_source=self.panel))
        texts = vbox(None, (0, 0, 0, 0), 2)
        texts.addWidget(Text("循环砍价", "h2"))
        texts.addWidget(Text("找商人 → 砍价 → 关商店", "muted"))
        head.addLayout(texts, 1)
        self.column.addLayout(head)
        self.spin = Slider()  # the slider and the number (Leo 2026-11-09)
        self.spin.setRange(1, most)
        self.spin.setSuffix("次")
        self.spin.setValue(loops)
        # Leo 2026-10-11: standing at the merchant skips 主页 and the
        # cartridge.  Leo 2026-12-05: the game keeps the bargain experience,
        # so the loop runs the full count (no 传说 / 升星 stop).
        hints = (
            "最好先站在第一章商人（无聊收集狂大叔）面前再开始，会直接砍价",
            "会跑完设置的次数：砍价经验游戏会存起来，不用升星，到传说也不会停",
        )
        hint = "\n".join(t(line) for line in hints)
        self.column.addWidget(OptionRow("次数", self.spin, hint, grow=True, line=False))
        # Leo 2026-10-11: show the 停止 key as set in 设置, not changed here.
        self.column.addWidget(Text(stop_hint, "muted", wrap=True))
        buttons = hbox(None, (0, 4, 0, 0), 10)
        buttons.addWidget(Button("取消", "secondary", on_click=self.reject), 1)
        self.start_button = Button("开始砍价", "primary", "play", on_click=self.accept)
        buttons.addWidget(self.start_button, 1)
        self.column.addLayout(buttons)


# Where the run meets the merchant (Leo 2026-11-18: players said the square
# gets stuck).  Each option carries its cartridge's picture.
PLACE_LABELS = {PLACE_SQUARE: "广场", PLACE_CHAPTER1: "第一章"}
PLACE_PICTURES = {PLACE_SQUARE: "SQUARE_SHELL", PLACE_CHAPTER1: "S1"}


class PlaceSwitch(QWidget):
    """广场 | 第一章 on the banner: where to buy, cook and sell."""

    def __init__(self, parent=None):
        super().__init__(parent)
        row = hbox(self, (0, 0, 0, 0), 4)
        self.options = Segmented(TRADE_PLACES, PLACE_SQUARE, labels=PLACE_LABELS)
        row.addWidget(self.options)
        self.tip = InfoTip("在哪里买卖；选的地方进不去时，自动改去另一处")
        row.addWidget(self.tip)
        self.changed = self.options.changed

    def set_value(self, value: str) -> None:
        self.options.set_value(value)


class TradePage(Page):
    interval = 2000

    def __init__(self):
        super().__init__("shellTrade", "跑商")
        self.banner = self.set_hero(Hero("今天没有要卖的", "trade", LOW))
        self.place = self.banner.add_chip(PlaceSwitch())
        self.place.changed.connect(lambda value: self._set(TRADE_PLACE_KEY, value))
        self.batch_chip = self.banner.add_chip(BatchChip(BATCH_KEY))
        self.status = self.banner.add_chip(StateChip())
        self.status.hide()
        self.start_box = self.banner.set_start(
            StartBox("开始跑商", lambda: self._start(False), lambda: self._start(True))
        )
        self.start_button = self.start_box.button

        steps, grid = hold(StepRow, least=(294, 370), share=(0.0, 1.0), spacing=PAGE_GAP)
        self.buy_card = self._step_card("shopping-cart", "买", "买", BUY_HINT)
        self.cook_card = self._step_card("chef-hat", "做料理", "制作料理", COOK_HINT)
        self.sell_card = self._step_card("coins", "卖", "卖", SELL_HINT)
        grid.addWidget(self.buy_card)
        grid.addWidget(self.cook_card)
        self.body.addWidget(steps)
        self.body.addWidget(self.sell_card)
        # Built when first opened: 31 small charts nobody may ever look at.
        self.favorites_window: FavoritesWindow | None = None
        self.zero_note = ZeroNote(self.view)
        self._build_buy()
        self._build_cook()
        self._build_sell()
        self.body.addStretch(1)
        self._picked_day: int | None = None

    def task(self):
        return data.task_by_name(TASK_NAME)

    # ---------------------------------------------------------------- steps

    def _step_card(self, icon_name: str, title: str, key: str, hint: tuple[str, ...]) -> Card:
        card = Card()
        column = vbox(card, (18, 11, 18, 12), 9)
        head = Heading(icon_name, title, "\n".join(t(line) for line in hint))
        done = pill("", "ok")
        done.hide()
        head.add(done)
        toggle = Toggle(True)
        toggle.toggled.connect(lambda on, k=key: self._set(k, bool(on)))
        head.add(toggle)
        column.addWidget(head)
        card.column = column
        card.head = head
        card.toggle = toggle
        card.key = key
        card.done = done
        return card

    def _set(self, key: str, value) -> None:
        task = self.task()
        if task is not None:
            task.config[key] = value
        self.refresh()

    def _build_buy(self) -> None:
        column = self.buy_card.column
        # Leo 2026-11-13: the row opens the 收藏清单 chart (which goods to
        # favourite in the game); it only shows, the tool still buys whatever
        # the player has favourited.  The picture is the 广场卡带, or story
        # cartridge 1 when the player trades with the chapter 1 merchant.
        self.favorites_row = FavoritesRow(data.cartridge_picture(PLACE_PICTURES[PLACE_SQUARE]))
        self.favorites_row.clicked.connect(self._toggle_favorites)
        column.addWidget(self.favorites_row)
        self.bargain_button = BargainRow(data.bargain_picture())
        self.bargain_button.clicked.connect(self._open_bargain)
        column.addWidget(self.bargain_button)
        self.bargain_running = QWidget()
        running = hbox(self.bargain_running, (0, 0, 0, 0), 8)
        running.addWidget(IconLabel("loader-circle", 15, "primary"))
        self.bargain_state = Text("砍价执行中", "sub", wrap=True)
        running.addWidget(self.bargain_state, 1)
        self.bargain_stop = Button(
            "停止", "danger", "square", size="sm", on_click=self._stop_bargain
        )
        running.addWidget(self.bargain_stop)
        self.bargain_running.hide()
        column.addWidget(self.bargain_running)
        self.bargain_key = Text("", "muted", wrap=True)
        self.bargain_key.hide()
        column.addWidget(self.bargain_key)
        column.addStretch(1)

    def _build_cook(self) -> None:
        task = self.task()

        def options(key: str) -> list[str]:
            return list(((task.config_type.get(key) or {}).get("options") or []) if task else [])

        def tiles(key: str, title: str, note: str = "") -> tuple[QWidget, Text, dict]:
            box, flow = hold(BalancedFlow, 7)
            made = {}
            for name in options(key):
                tile = DishTile(name)
                tile.clicked.connect(lambda k=key, n=name: self._toggle_dish(k, n))
                flow.addWidget(tile)
                made[name] = tile
            line = QWidget()
            row = hbox(line, (0, 0, 0, 0), 0)
            names = vbox(None, (0, 0, 0, 0), 1)
            names.addStretch(1)
            names.addWidget(Text(title, "h3", elide=True))
            words = Text(note, "muted", wrap=True)
            words.setVisible(bool(note))
            names.addWidget(words)
            names.addStretch(1)
            left = QWidget()
            left.setLayout(names)
            left.setFixedWidth(88)
            row.addWidget(left)
            row.addWidget(box, 1)
            return line, words, made

        first, _note, self.dishes = tiles("料理清单", "料理")
        second, _note, self.five = tiles("5星料理", "5 星", "点选才做")
        # Leo 2026-11-10: 额外料理 are cooked last.
        third, self.extra_note, self.extra = tiles(EXTRA_DISHES_KEY, "额外", "最后才做")
        self.dish_rows = QWidget()
        rows = vbox(self.dish_rows, (0, 0, 0, 0), 8)
        for index, line in enumerate((first, second, third)):
            if index:
                rows.addWidget(Separator())
            rows.addWidget(line)
        self.cook_card.column.addWidget(self.dish_rows)
        self.cook_card.column.addStretch(1)

    def _toggle_dish(self, key: str, name: str) -> None:
        task = self.task()
        if task is None:
            return
        options = list((task.config_type.get(key) or {}).get("options") or [])
        # The list keeps the order the dishes were ticked: that is the order
        # they are cooked in, inside their group (2026-12-01 「按照自己点的顺序」).
        # A dish ticked again goes to the end; 街头烤鸡肉串 stays last.
        selected = [option for option in (task.config.get(key) or []) if option in options]
        selected = list(dict.fromkeys(selected))
        if name in selected:
            selected.remove(name)
        else:
            selected.append(name)
        if LAST_DISH in selected:
            selected = [dish for dish in selected if dish != LAST_DISH] + [LAST_DISH]
        task.config[key] = selected
        self.refresh()

    def _build_sell(self) -> None:
        card = self.sell_card
        # The calendar's own words sit in the card's head, after 「卖」.
        title = hbox(None, (8, 0, 0, 0), 12)
        title.addWidget(Text("出售日历", "h3"))
        self.cal_sub = Text("", "muted", elide=True)
        title.addWidget(self.cal_sub, 1)
        # Shown in the month the game's table changes, until it has.
        self.cal_change = pill("")
        self.cal_change.hide()
        title.addWidget(self.cal_change)
        row = card.head.row
        row.insertLayout(3, title, 1)
        row.setStretch(4, 0)

        body, split = hold(StepRow, least=(400, 370), share=(3.0, 1.0), spacing=18)
        self.cal_box = QWidget()
        self.cal_grid = QGridLayout(self.cal_box)
        self.cal_grid.setContentsMargins(0, 0, 0, 0)
        self.cal_grid.setSpacing(5)
        split.addWidget(self.cal_box)
        side = SalePanel()
        column = vbox(side, (19, 0, 0, 0), 6)
        self.day_panel = QWidget()
        self.day_layout = vbox(self.day_panel, (0, 0, 0, 0), 4)
        column.addWidget(self.day_panel)
        column.addStretch(1)
        self._build_assets(column)
        note = hbox(None, (0, 0, 0, 0), 7)
        words = Text(
            "招募书、史莱姆要打开并填数量才卖，没填就不卖，填 0 是全卖", "muted", wrap=True
        )
        note.addWidget(LeadIcon("info", 15, "tag_ink", words))
        note.addWidget(words, 1)
        column.addLayout(note)
        split.addWidget(side)
        card.column.addWidget(body)
        self._cells: dict[int, DayCell] = {}
        self._cal_key = None
        self._panel_key = None
        self._panel_checks: dict[str, CheckBox] = {}
        self._panel_items: dict[str, SaleItem] = {}

    def _build_assets(self, column) -> None:
        from src.tasks.map_trade import asset_keep as keep

        # 招募书: one number for all three tiers.  Only how much to keep is
        # asked, never what the player owns (Leo: 「只要说要留多少就好」).
        boxes = QWidget()
        row = hbox(boxes, (0, 0, 0, 0), 8)
        row.addWidget(Text("三种加起来，留够招募", "sub"))
        self.contract_box = KeepBox(steppers=True, digits=3)
        self.contract_box.setFixedWidth(self.contract_box.sizeHint().width())
        row.addWidget(self.contract_box)
        row.addWidget(Text("个 5 星角色", "sub"))
        row.addStretch(1)
        self.contract_block = AssetBlock(
            keep.CONTRACTS_NAME,
            boxes,
            hint="工具会自动计算招募书数量进行贩售",
            pictures=[data.item_picture(item) for item in keep.CONTRACT_TIERS],
        )
        self._wire_keep(self.contract_box, keep.CONTRACT_KEEP_KEY)
        self.contract_block.toggled.connect(
            lambda on: self._switch_asset(keep.SELL_CONTRACTS_KEY, on)
        )
        column.addWidget(self.contract_block)

        # 史莱姆: one box per colour.
        boxes = QWidget()
        row = hbox(boxes, (0, 0, 0, 0), 8)
        self.slime_boxes: dict[str, KeepBox] = {}
        for item, key in keep.SLIMES:
            row.addWidget(Picture(data.item_picture(item), fixed=QSize(24, 24)))
            box = KeepBox(item)
            self._wire_keep(box, key)
            row.addWidget(box, 1)
            self.slime_boxes[key] = box
        self.slime_block = AssetBlock(
            "史莱姆", boxes, pictures=[data.item_picture(item) for item, _key in keep.SLIMES]
        )
        self.slime_block.toggled.connect(lambda on: self._switch_asset(keep.SELL_SLIMES_KEY, on))
        column.addWidget(self.slime_block)

    def _wire_keep(self, box: KeepBox, key: str) -> None:
        box.changed.connect(lambda text, k=key, b=box: self._keep_typed(k, b, text))
        box.settled.connect(lambda b=box: self._keep_settled(b))

    def _keep_typed(self, key: str, box: KeepBox, text: str) -> None:
        task = self.task()
        if task is not None:
            # Saved as typed: what the box shows is what a run uses.
            task.config[key] = text
        if not box.is_zero() and self.zero_note.anchor() is box:
            self.zero_note.dismiss()
        self.refresh()

    def _keep_settled(self, box: KeepBox) -> None:
        # Leo 2026-11-10: 0 sells everything, so say so the moment it is typed.
        if box.is_zero() and box.isVisible():
            self.zero_note.show_under(box)

    def _switch_asset(self, key: str, on: bool) -> None:
        self.zero_note.dismiss()
        self._set(key, bool(on))

    def _refresh_assets(self, config) -> None:
        from src.tasks.map_trade import asset_keep as keep

        selling = bool(config.get("卖", True))
        for block in (self.contract_block, self.slime_block):
            block.setEnabled(selling)

        on = bool(config.get(keep.SELL_CONTRACTS_KEY, False))
        self.contract_block.set_on(on)
        self.contract_box.set_text(config.get(keep.CONTRACT_KEEP_KEY, ""))
        amount = keep.parse_keep(config.get(keep.CONTRACT_KEEP_KEY, ""))
        if not on:
            self.contract_block.set_state("不卖")
        elif amount is None:
            self.contract_block.set_state("还没填，不会卖", alarm=True)
        elif amount == 0:
            self.contract_block.set_state("填 0 会全卖", alarm=True)
        else:
            self.contract_block.set_state(
                tf("每月 {day} 号卖，留着能招募", day=keep.CONTRACT_SALE_DAY)
            )

        on = bool(config.get(keep.SELL_SLIMES_KEY, False))
        self.slime_block.set_on(on)
        amounts = []
        for key, box in self.slime_boxes.items():
            box.set_text(config.get(key, ""))
            amounts.append(keep.parse_keep(config.get(key, "")))
        if not on:
            self.slime_block.set_state("不卖")
        elif all(amount is None for amount in amounts):
            self.slime_block.set_state("还没填，不会卖", alarm=True)
        elif any(amount == 0 for amount in amounts):
            self.slime_block.set_state("填 0 会全卖", alarm=True)
        else:
            self.slime_block.set_state(
                tf("每月 {day} 号卖，各留这么多", day=keep.SLIME_SALE_DAY)
            )
        # The warning stays on its box (the window may have been resized) and
        # leaves with it.
        noted = self.zero_note.anchor()
        if noted is not None:
            if noted.isVisibleTo(self) and noted.is_zero():
                self.zero_note.place()
            else:
                self.zero_note.dismiss()

    # ---------------------------------------------------------------- bargain
    # 循环砍价 (Leo 2026-10-11): a small icon in the 买 card opens the loop
    # count; while it runs the card says so with a 停止 that works like
    # 首页's, and the page stays here.

    def _bargain_task(self):
        return data.task_by_name(BARGAIN_TASK)

    def _open_bargain(self) -> None:
        from src.tasks.BargainLoopTask import LOOP_COUNT_KEY, loop_count

        task = self._bargain_task()
        if task is None:
            actions.start(None, self.window())
            return
        box, spin = self._bargain_dialog(task)
        if not box.exec():
            return
        task.config[LOOP_COUNT_KEY] = loop_count(spin.value())
        self._stay_on_start = True
        try:
            actions.start(task, self.window())
        finally:
            self._stay_on_start = False
        self.refresh()

    def _bargain_dialog(self, task):
        from src.tasks.BargainLoopTask import DEFAULT_LOOPS, LOOP_COUNT_KEY, MAX_LOOPS, loop_count

        loops = loop_count(task.config.get(LOOP_COUNT_KEY, DEFAULT_LOOPS))
        box = BargainDialog(self.window(), loops, MAX_LOOPS, self._stop_key_hint())
        return box, box.spin

    @staticmethod
    def _stop_key_hint() -> str:
        from src.ui.shell import hotkeys

        stop = hotkeys.keys()[hotkeys.STOP]
        if stop == hotkeys.NONE:  # Leo 2026-10-20: the stop key can be off
            return t("停止键已关闭，可在「今天」按「停止」")
        return tf("按 {stop} 可随时停止，按键在设置里改", stop=stop)

    def keep_page_on_start(self) -> bool:
        """A start from here that stays on this page (循环砍价)."""
        return bool(getattr(self, "_stay_on_start", False))

    def _stop_bargain(self) -> None:
        from src.ui.shell import clone_flow

        self._bargain_stopping = True
        self._show_bargain_stopping(True)
        self.bargain_stop.repaint()
        if not data.busy() and clone_flow.remote_task() is not None:
            clone_flow.remote_control("stop")
        else:
            actions.stop(data.current_task())
        self.refresh()

    def _show_bargain_stopping(self, on: bool) -> None:
        self.bargain_stop.set_label("正在停止…" if on else "停止")
        self.bargain_stop.set_icon_name("loader-circle" if on else "square")
        self.bargain_stop.setEnabled(not on)

    def _refresh_bargain(self) -> None:
        from src.ui.shell import clone_flow

        task = self._bargain_task()
        current = data.current_task()
        if current is None:
            # A run handed to the 桌面分身 is shown here too.
            remote = clone_flow.remote_task()
            current = remote if getattr(remote, "name", "") == BARGAIN_TASK else None
        running = task is not None and (current is task or getattr(current, "remote", False))
        if running:
            done = str((getattr(current, "info", None) or {}).get("已砍价次数") or "")
            self.bargain_state.set_text(
                tf("砍价执行中 {done}", done=done) if done else "砍价执行中"
            )
            stopping = current is task and not getattr(task, "enabled", True)
            self._show_bargain_stopping(stopping or getattr(self, "_bargain_stopping", False))
        else:
            self._bargain_stopping = False
            self._show_bargain_stopping(False)
        self.bargain_running.setVisible(running)
        if running:
            self.bargain_key.set_text(self._stop_key_hint())
        self.bargain_key.setVisible(running)
        self.bargain_button.setVisible(not running)
        self.bargain_button.setEnabled(task is not None and actions.can_start())

    # ---------------------------------------------------------------- calendar

    def _fill_calendar(self, today: date, days: dict, assets: dict | None = None) -> None:
        assets = assets or {}
        first_weekday, count = month_calendar.monthrange(today.year, today.month)
        shown = {}
        for day in range(1, count + 1):
            items = list(dict.fromkeys(entry.item for entry in days.get(day, ())))
            # 招募书 / 史莱姆 the player set up are sold that day too (Leo
            # 2026-11-10 「那我的出售日曆也要列出來」).
            shown[day] = [*items, *(line.item for line in assets.get(day, ()))]
        key = (today.year, today.month, tuple(tuple(items) for items in shown.values()))
        if key == self._cal_key:
            return
        self._cal_key = key
        clear_layout(self.cal_grid)
        self._cells = {}
        # A month of six weeks gets lower cells: the page still fits one window.
        weeks = -(-(first_weekday + count) // 7)
        height = 56 if weeks <= 5 else 46
        for column, name in enumerate("一二三四五六日"):
            label = Text(name, "muted")
            label.setAlignment(Qt.AlignCenter)
            self.cal_grid.addWidget(label, 0, column)
        for day, items in shown.items():
            position = first_weekday + day - 1
            cell = DayCell(day, items, height)
            cell.clicked.connect(self._pick_day)
            self.cal_grid.addWidget(cell, 1 + position // 7, position % 7)
            self._cells[day] = cell
        # A tall panel beside it leaves the weeks together at the top.
        self.cal_grid.setRowStretch(7, 1)
        self.cal_sub.set_text(
            tf(
                "{month} 月 · {time} 更新 · 点一天看要卖什么",
                month=today.month,
                time=data.sale_refresh_clock(),
            )
        )

    def _pick_day(self, day: int) -> None:
        self._picked_day = day
        self._panel_key = None
        self.refresh()

    @staticmethod
    def _ticked(config, day: int, entries, change: date | None) -> set[str]:
        """The items of ``day`` that will be sold, as the settings stand."""
        from src.tasks.map_trade.sale_days import day_items, sale_day_key, ticks_after_change

        if change is not None and day >= change.day:
            return set(ticks_after_change(config, day))
        key = sale_day_key(day)
        if key in config:
            return set(config.get(key) or [])
        return set(day_items(entries))

    def _fill_day_panel(
        self, today: date, day: int, entries, task, assets=(), change: date | None = None
    ) -> None:
        # From the day the game's table changes, the panel shows what will be
        # sold then; those ticks are set when the day comes, not before.
        waiting = change is not None and day >= change.day
        selected = set() if task is None else self._ticked(task.config, day, entries, change)
        panel_key = (
            day,
            tuple(sorted(selected)),
            (tuple(entry.item for entry in entries), tuple(assets), waiting),
        )
        if panel_key == self._panel_key:
            return
        same_day = self._panel_key is not None and (panel_key[0], panel_key[2]) == (
            self._panel_key[0],
            self._panel_key[2],
        )
        self._panel_key = panel_key
        if same_day:
            # Only the ticks changed (a click here): keep the boxes so the
            # one just clicked can play its tick instead of being rebuilt.
            for item, line in self._panel_items.items():
                line.set_ticked(item in selected)
            return
        self._panel_checks = {}
        self._panel_items = {}
        clear_layout(self.day_layout)
        head = hbox(None, (0, 0, 0, 0), 12)
        date_label = Text(f"{today.month} / {day}", "bigdate")
        head.addWidget(date_label, 0, Qt.AlignVCenter)
        is_today = day == today.day
        total = len(entries) + len(assets)
        if total:
            words = tf("今天 · {n} 件" if is_today else "{n} 件", n=total)
        else:
            words = "这天没有要卖的"
        head.addWidget(Text(words, "muted"), 1, Qt.AlignVCenter)
        self.day_layout.addLayout(head)
        across, gap = (2, 9) if total <= 4 else (3, 5)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18 if across == 2 else 10)
        grid.setVerticalSpacing(0)
        for column in range(across):
            grid.setColumnStretch(column, 1)
        lines = []
        for entry in entries:
            note = tf("留 {n}", n=f"{entry.reserve:,}") if entry.reserve else ""
            line = SaleItem(entry.item, note, gap=gap)
            check = line.add_check(entry.item in selected, not waiting)
            check.toggled.connect(lambda on, d=day, item=entry.item: self._tick_item(d, item, on))
            self._panel_checks[entry.item] = check
            self._panel_items[entry.item] = line
            lines.append(line)
        for asset in assets:
            # Decided by the switch and the number below, not a tick.
            if asset.keep == 0:
                lines.append(SaleItem(asset.item, "全卖", "bad", gap))
            elif asset.recruits:
                lines.append(SaleItem(asset.item, tf("留 {n} 个 5 星", n=asset.keep), gap=gap))
            else:
                lines.append(SaleItem(asset.item, tf("留 {n}", n=f"{asset.keep:,}"), gap=gap))
        for index, line in enumerate(lines):
            grid.addWidget(line, index // across, index % across)
        self.day_layout.addLayout(grid)
        if waiting:
            self.day_layout.addWidget(
                Text(
                    tf(
                        "这是 {month}/{day} 游戏改版后的内容，到那天才能改勾选",
                        month=change.month,
                        day=change.day,
                    ),
                    "muted",
                    wrap=True,
                )
            )

    def _tick_item(self, day: int, item: str, on: bool) -> None:
        from src.tasks.map_trade.sale_days import day_items, sale_day_key

        task = self.task()
        entries = data.sale_days().get(day, ())
        _days, change = data.month_sale_days()
        if task is None or not entries or (change is not None and day >= change.day):
            return  # the dates after the table change are ticked once it has changed
        options = day_items(entries)
        key = sale_day_key(day)
        selected = set(task.config.get(key) or []) if key in task.config else set(options)
        if on:
            selected.add(item)
        else:
            selected.discard(item)
        task.config[key] = [option for option in options if option in selected]
        self.refresh()

    # ---------------------------------------------------------------- favourites, start

    def _toggle_favorites(self) -> None:
        if self.favorites_window is None:
            self.favorites_window = FavoritesWindow(self.window())
            self.favorites_window.closed.connect(lambda: self.favorites_row.set_open(False))
        if self.favorites_window.isVisible():
            self.favorites_window.close_now()
            return
        self.favorites_window.open_now()
        self.favorites_row.set_open(True)

    def let_go(self) -> None:
        # It hangs on the tool's window, not on this page.
        window, self.favorites_window = self.favorites_window, None
        if window is not None:
            window.close_now()
            window.deleteLater()

    def hideEvent(self, event):
        # Another page is opened: the chart belongs to this one.
        if self.favorites_window is not None and not event.spontaneous():
            self.favorites_window.close_now()
        super().hideEvent(event)

    def _start(self, in_clone: bool) -> None:
        if in_clone:
            start_place.start_in_clone(self.window(), self.task())
        else:
            actions.start(self.task(), self.window(), here=True)
        self.refresh()

    # ---------------------------------------------------------------- refresh

    def refresh(self) -> None:
        self.batch_chip.refresh()
        task = self.task()
        if task is None:
            self.start_button.setEnabled(False)
            return
        config = task.config
        current = data.current_task()
        phases = data.trade_phases_done()
        running = current is task
        if running:
            self.status.show_state("正在跑", "run")
        elif data.done_today(TASK_NAME):
            self.status.show_state("今天跑完了", "ok")
        elif any(phases.values()):
            self.status.show_state("今天跑了一部分", "warn")
        else:
            self.status.show_state("")
        self.start_button.setEnabled(actions.can_start())
        place = trade_place(config)
        self.place.set_value(place)
        self.favorites_row.set_picture(data.cartridge_picture(PLACE_PICTURES[place]))
        self._refresh_bargain()

        for card, phase in (
            (self.buy_card, "买"),
            (self.cook_card, "制作料理"),
            (self.sell_card, "卖"),
        ):
            card.toggle.set_checked_quietly(bool(config.get(card.key, True)))
            card.done.set_text("今天已做" if phases.get(phase) else "")
            card.done.setVisible(bool(phases.get(phase)))

        def in_ticked_order(key: str, tiles: dict) -> list[str]:
            # The badges show the cooking order = the order they were ticked.
            return list(dict.fromkeys(name for name in config.get(key) or [] if name in tiles))

        picked = in_ticked_order("料理清单", self.dishes)
        order = [name for name in picked if name != LAST_DISH]
        for name, tile in self.dishes.items():
            if name == LAST_DISH:
                tile.set_state(name in picked, t("末"))
            else:
                tile.set_state(name in picked, str(order.index(name) + 1) if name in order else "")
        five = in_ticked_order("5星料理", self.five)
        for name, tile in self.five.items():
            tile.set_state(name in five, str(five.index(name) + 1) if name in five else "")
        extra = in_ticked_order(EXTRA_DISHES_KEY, self.extra)
        for name, tile in self.extra.items():
            tile.set_state(name in extra, str(extra.index(name) + 1) if name in extra else "")
        # They are sold only by the game's new table: cooked from then on.
        start = data.extra_dishes_from()
        self.extra_note.set_text(
            tf("{month}/{day} 改版后才做", month=start.month, day=start.day)
            if start is not None
            else "最后才做"
        )
        cooking_on = bool(config.get("制作料理", True))
        self.dish_rows.setEnabled(cooking_on)
        self._refresh_assets(config)

        today = data.sale_date()
        days, change = data.month_sale_days(today)
        assets = data.asset_sale_days(config)
        self._fill_calendar(today, days, assets)
        self.cal_change.set_text(
            tf("{month}/{day} 起换成改版后的内容", month=change.month, day=change.day)
            if change is not None
            else ""
        )
        self.cal_change.setVisible(change is not None)
        from src.tasks.map_trade.sale_days import day_items

        for day, cell in self._cells.items():
            entries = days.get(day, ())
            unticked = 0
            if entries:
                unticked = len(set(day_items(entries)) - self._ticked(config, day, entries, change))
            cell.set_state(
                day == today.day,
                day == (self._picked_day or today.day),
                unticked,
                past=day < today.day,
            )

        # What the banner counts is what a run sells today: the ticked goods
        # and the 招募书 / 史莱姆 the player set up.
        ticked = self._ticked(config, today.day, days.get(today.day, ()), change)
        selling = len(set(day_items(days.get(today.day, ()))) & ticked)
        selling += len(assets.get(today.day, ()))
        self.banner.set_number(selling or None)
        self.banner.set_title("件今天要卖" if selling else "今天没有要卖的")

        picked_day = self._picked_day or today.day
        lines = tuple(assets.get(picked_day, ()))
        self._fill_day_panel(today, picked_day, days.get(picked_day, ()), task, lines, change)
