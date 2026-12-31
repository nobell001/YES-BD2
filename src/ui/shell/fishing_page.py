"""自动钓鱼: when to stop, where to fish, which rods to buy, what to sell, one start.

Leo 2026-12-09 「開發釣魚功能 用桌面分身」: its own page in the sidebar.
开始钓鱼 runs FishingTask (src/tasks/FishingTask.py) from 主页, the 码头 or the
fishing scene, here or in the clone (src/ui/shell/clone_flow.py).
Leo 2026-12-22 「釣魚釣幾次不需要」: it fishes until the player stops it, for
some hours, or until the bag is full; 自动补图鉴 also ends once no fish is
missing (YES-BD2 #170, Leo 2026-12-23 「170說的是補圖鑑」).
"""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QFrame, QPushButton, QSizePolicy, QWidget

from src.ui.shell import actions, clone_flow, data, icons, motion, start_place, theme
from src.ui.shell.hero import ART_DIR, TALL, ChipButton, Hero, StartBox
from src.ui.shell.page import PAGE_GAP, Page
from src.ui.shell.trade_assets import StepRow, hold
from src.ui.shell.widgets import (
    Card,
    CheckBox,
    Heading,
    InfoTip,
    MiniButton,
    Segmented,
    SwitchRow,
    Text,
    Toggle,
    attach_hint,
    fade,
    hbox,
    mix,
    t,
    tf,
    vbox,
)

TASK = "FishingTask"
NAMES_WIDTH = 326  # px for the names of a price's rods, 1200 px window


def _keys():
    from src.tasks import FishingTask as task_file

    return task_file


class LakeHero(Hero):
    """The banner with the chosen spot's own picture in a big circle at the
    right (不换: a map pin)."""

    WIDEST = 626  # how far the picture reaches in from the right
    LEAST = 330  # narrower than this it stays away
    WORDS = 340  # the words' room beside it

    def __init__(self, title: str):
        self.spot = 0
        super().__init__(title, "", TALL)
        self.figure.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_spot(self, index: int) -> None:
        """0: 不换; else 1.. in the order of the game's spots."""
        if index != self.spot:
            self.spot = index
            self.change_ground()

    def ground_key(self) -> tuple:
        return (self.spot, self._reach(), self._start_width())

    def _start_width(self) -> int:
        return self.start.sizeHint().width() if self.start is not None else 0

    def _reach(self) -> int:
        used = 24 + self.WORDS + 40
        if not self.number.isHidden():
            used += self.number.sizeHint().width() + 20
        reach = min(self.WIDEST, int(card_width(self)) - used)
        return reach if reach >= self.LEAST else 0

    def _fit_figure(self) -> None:
        """The empty place that keeps the words off the picture."""
        side = 22 + 20 + self._start_width()
        room = max(0, self._reach() - side)
        self.figure.setFixedSize(room, 10)
        self._room.setFixedWidth(room)  # so the chips go on to a second line
        self.figure.setVisible(room > 0)

    def set_number(self, value, of: str = "") -> None:
        super().set_number(value, of)
        self._fit_figure()

    def picture(self) -> QPixmap:
        return QPixmap(str(ART_DIR / f"lake-{self.spot}.jpg")) if self.spot else QPixmap()

    def part(self, picture: QPixmap, area: QRectF) -> QRectF:
        """What of the picture shows: around the horizon, where the shores are."""
        tall = picture.width() * area.height() / area.width()
        return QRectF(0, (picture.height() - tall) * 0.45, picture.width(), tall)

    def paint_ground(self, painter: QPainter, box: QRectF) -> None:
        painter.fillRect(box, theme.color("hero"))
        reach = self._reach()
        if not reach:
            return
        high = float(self.top.height())
        radius, middle = 356.0, QPointF(box.right() - reach + 356.0, 110.0)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(theme.color("primary", 0.45), 1.25))
        painter.drawEllipse(middle, radius + 16, radius + 16)
        painter.setPen(QPen(theme.color("primary", 0.25), 1.25, Qt.DashLine))
        painter.drawEllipse(middle, radius + 36, radius + 36)
        circle, top = QPainterPath(), QPainterPath()
        circle.addEllipse(middle, radius, radius)
        top.addRect(QRectF(box.left(), 0, box.width(), high))
        painter.setClipPath(circle.intersected(top))
        area = QRectF(box.right() - reach, 0, reach, high)
        picture = self.picture()
        if picture.isNull():
            painter.fillRect(area, mix(theme.color("hero"), theme.color("primary"), 0.12))
            free = reach - 22 - self._start_width()  # what the start button leaves
            if free >= 72:
                pin = QRectF(box.right() - reach + free / 2 - 28, high / 2 - 28, 56, 56)
                icons.paint(painter, pin, "map-pin", theme.color("tag_ink"), 1.3)
            return
        painter.drawPixmap(area, picture, self.part(picture, area))


def card_width(card: Card) -> float:
    margins = card.contentsMargins()
    return card.width() - margins.left() - margins.right()


class RodBar(QAbstractButton):
    """One price tier: taller = dearer, violet while its rod will be bought."""

    HEIGHT = 92

    def __init__(self, high: int, hint: str, parent=None):
        super().__init__(parent)
        self._high = high
        self.setCheckable(True)  # checked: the tier whose rods show below
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._buy = motion.Tween(self, self.update, 200, 0.0)
        self._hover = motion.HoverFade(self, self.update)
        attach_hint(self, t(hint))

    def set_buy(self, on: bool) -> None:
        if float(self._buy.target) != float(on):
            self._buy.go(1.0 if on else 0.0)

    def sizeHint(self) -> QSize:
        return QSize(80, self.HEIGHT)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        buy, corner = float(self._buy.value), float(theme.shape("button"))
        high = self._high - 4 + 3 * float(self._hover.value)
        box = QRectF(4, self.height() - 4 - high, self.width() - 8, high)
        path = QPainterPath()
        path.addRoundedRect(box, corner, corner)
        painter.fillPath(path, mix(theme.color("well"), theme.color("primary"), buy))
        if buy < 1.0:
            painter.save()
            painter.setClipPath(path)
            painter.setOpacity(1.0 - buy)
            painter.setPen(QPen(theme.color("well2"), 6))
            x = box.left() - box.height()
            while x < box.right():
                painter.drawLine(QPointF(x, box.bottom()), QPointF(x + box.height(), box.top()))
                x += 17
            painter.restore()
        if self.isChecked():
            painter.setPen(QPen(theme.color("primary"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(box.adjusted(-3, -3, 3, 3), corner + 3, corner + 3)


class RodCard(Card):
    """「自动买更好的钓竿」: the four prices, each bought or not, and which of its
    rods (Leo 12-19 「每個檔位也可以選擇要不要買」「那你其他檔位的 不能選嗎」)."""

    HIGH = (34, 48, 64, 84)

    def __init__(self, config: Callable, save: Callable, parent=None):
        super().__init__(parent)
        self._config, self._save = config, save
        keys = _keys()
        self.prices = tuple(keys.rods.TIER_PRICES)
        self._rod = {}  # price -> the rod to go back to when it is ticked again
        column = vbox(self, (18, 12, 18, 14), 12)
        head = Heading(
            "fish",
            "自动买更好的钓竿",
            "银币够时从钓鱼场景的商店买下面各级选好的钓竿，买好就换上；只买比身上最好的更高级的",
        )
        self.toggle = head.add(Toggle(False))
        self.toggle.toggled.connect(lambda on: save(keys.BUY_ROD_KEY, bool(on)))
        column.addWidget(head)
        self.block = QWidget()
        inner = vbox(self.block, (0, 0, 0, 0), 10)
        row = hbox(None, (0, 0, 0, 0), 0)
        self.bars: dict[int, RodBar] = {}
        self.ticks: dict[int, CheckBox] = {}
        for price, high in zip(self.prices, self.HIGH):
            tier = vbox(None, (0, 0, 0, 0), 6)
            bar = RodBar(high, "选这一级买哪一支")
            bar.clicked.connect(lambda _on=False, price=price: self.show_tier(price))
            tick = CheckBox(f"{price:,}")
            attach_hint(tick, tf("{price} 银币的钓竿", price=f"{price:,}"))
            tick.toggled.connect(lambda on, price=price: self._tick(price, on))
            self.bars[price], self.ticks[price] = bar, tick
            tier.addWidget(bar)
            tier.addWidget(tick, 0, Qt.AlignHCenter)
            row.addLayout(tier, 1)
        inner.addLayout(row)
        line = hbox(None, (0, 4, 0, 0), 10)
        line.addWidget(Text("买哪一支", "h3"))
        self.price = Text("", "muted")
        line.addWidget(self.price)
        line.addStretch(1)
        inner.addLayout(line)
        self.picks: dict[int, Segmented] = {}
        for price in self.prices:
            pick = Segmented(keys.ROD_TIER_CHOICES[price][1:], stretch=True)
            pick.changed.connect(lambda name, price=price: self._pick(price, name))
            pick.hide()
            self.picks[price] = pick
            inner.addWidget(pick)
        column.addWidget(self.block)
        column.addStretch(1)
        self.tier = self.prices[1]
        self.show_tier(self.tier)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Only now is the style on: its padding counts.
        for pick in self.picks.values():
            self._make_room(pick.findChildren(QPushButton))

    @staticmethod
    def _make_room(buttons) -> None:
        """A name longer than its third of the row (「Penetrating Spear」 lost
        both ends) takes room from the short ones; other rows stay in thirds."""
        for button in buttons:
            button.ensurePolished()
        widest = max(button.sizeHint().width() for button in buttons)
        if widest * len(buttons) <= NAMES_WIDTH:
            return
        for button in buttons:
            button.setStyleSheet("padding: 0px 8px;")
            button.setMinimumWidth(button.sizeHint().width())

    def show_tier(self, price: int) -> None:
        self.tier = price
        for one, bar in self.bars.items():
            bar.setChecked(one == price)
            self.picks[one].setVisible(one == price)
        self.price.set_text(f"{price:,}")

    def _tick(self, price: int, on: bool) -> None:
        keys = _keys()
        name = self._rod.get(price) or keys.ROD_TIER_CHOICES[price][1]
        self._save(keys.ROD_TIER_KEYS[price], name if on else keys.NO_ROD)
        self.show_tier(price)
        self.refresh()

    def _pick(self, price: int, name: str) -> None:
        self._save(_keys().ROD_TIER_KEYS[price], name)
        self.refresh()

    def refresh(self) -> None:
        keys, config = _keys(), self._config() or {}
        on = bool(config.get(keys.BUY_ROD_KEY, False))
        self.toggle.set_checked_quietly(on)
        # Off: its tiers fade and take no presses (Leo 12-19 「都要淡化」).
        fade(self.block, on)
        for price in self.prices:
            choices = keys.ROD_TIER_CHOICES[price]
            name = str(config.get(keys.ROD_TIER_KEYS[price], keys.ROD_TIER_DEFAULTS[price]))
            if name not in choices:
                name = keys.ROD_TIER_DEFAULTS[price]
            buy = name != keys.NO_ROD
            if buy:
                self._rod[price] = name
            self.bars[price].set_buy(buy)
            self.ticks[price].set_checked_quietly(buy)
            self.picks[price].set_value(self._rod.get(price, choices[1]))
            self.picks[price].setEnabled(buy)


class BaitRange(QWidget):
    """「少于 20 就买」 to 「买到 100」 on one track with two knobs.

    Finer at the small end: half way along is a quarter of the most."""

    changed = Signal(int, int)
    EDGE = 10

    def __init__(self, most: int, parent=None):
        super().__init__(parent)
        self._most = most
        self.low, self.high = 20, 100
        self._held: str | None = None
        self.setFixedHeight(50)
        self.setMinimumWidth(180)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._knob = "high"  # the arrow keys move this one

    def set_values(self, low: int, high: int) -> None:
        if (low, high) != (self.low, self.high):
            self.low, self.high = low, high
            self.update()

    def _x(self, value: int) -> float:
        share = (max(0, min(self._most, value)) / self._most) ** 0.5
        return self.EDGE + (self.width() - 2 * self.EDGE) * share

    def value_at(self, x: float) -> int:
        share = max(0.0, min(1.0, (x - self.EDGE) / max(1, self.width() - 2 * self.EDGE)))
        value = self._most * share * share
        step = 5 if value < 100 else 10 if value < 300 else 50
        return min(self._most, int(round(value / step) * step))

    def move(self, knob: str, value: int) -> None:
        """One knob pushes the other along rather than passing it."""
        low, high = self.low, self.high
        if knob == "low":
            low = max(0, min(self._most - 1, value))
            high = max(high, low + 1)
        else:
            high = max(1, min(self._most, value))
            low = min(low, high - 1)
        if (low, high) != (self.low, self.high):
            self.low, self.high = low, high
            self.update()
            self.changed.emit(low, high)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        x = event.position().x()
        near_low = abs(x - self._x(self.low)) < abs(x - self._x(self.high))
        self._held = self._knob = "low" if near_low else "high"
        self.move(self._held, self.value_at(x))

    def mouseMoveEvent(self, event):
        if self._held:
            self.move(self._held, self.value_at(event.position().x()))

    def mouseReleaseEvent(self, _event):
        self._held = None

    def keyPressEvent(self, event):
        steps = {Qt.Key_Left: -1, Qt.Key_Down: -1, Qt.Key_Right: 1, Qt.Key_Up: 1}
        if event.key() in steps:
            value = self.low if self._knob == "low" else self.high
            self.move(self._knob, value + steps[event.key()])
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        live = self.isEnabled()
        left, right, y = self._x(self.low), self._x(self.high), self.height() - 12.0
        bar = float(theme.size("slider_track"))
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("well2"))
        painter.drawRoundedRect(QRectF(5, y - bar / 2, self.width() - 10, bar), bar / 2, bar / 2)
        on = theme.color("primary")
        if not live:
            on = mix(theme.color("well2"), theme.color("ink3"), 0.35)
        painter.setBrush(on)
        painter.drawRect(QRectF(left, y - bar / 2, right - left, bar))
        for x in (left, right):
            painter.setPen(QPen(on, 4))
            painter.setBrush(theme.color("knob" if live else "raised"))
            painter.drawEllipse(QPointF(x, y), 7, 7)
        font = theme.body_font(self.font())
        font.setPixelSize(theme.size("text_sm"))
        painter.setFont(font)
        metrics = QFontMetrics(font)
        less, more = tf("少于 {n} 就买", n=self.low), tf("买到 {n}", n=self.high)
        less_wide, more_wide = metrics.horizontalAdvance(less), metrics.horizontalAdvance(more)
        # Over their knobs, inside the track and never on each other.
        most = max(0.0, self.width() - more_wide)
        more_at = max(0.0, min(most, right - more_wide / 2))
        less_at = max(0.0, min(left - less_wide / 2, more_at - less_wide - 14))
        more_at = min(most, max(more_at, less_at + less_wide + 14))
        painter.setPen(theme.color("ink2") if live else theme.color("ink3"))
        painter.drawText(QPointF(less_at, metrics.ascent() + 2), less)
        painter.setPen(theme.color("tag_ink") if live else theme.color("ink3"))
        painter.drawText(QPointF(more_at, metrics.ascent() + 2), more)


class HourSteps(QFrame):
    """「−  +」 for the big number of hours; while it fishes the big number
    counts fish, so the hours stand between the two."""

    def __init__(self, on_step: Callable[[int], None], parent=None):
        super().__init__(parent)
        self.setProperty("segmented", True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        row = hbox(self, (4, 4, 4, 4), 2)
        self.less = MiniButton("minus", on_click=lambda: on_step(-1), colour="ink2")
        self.more = MiniButton("plus", on_click=lambda: on_step(1), colour="ink2")
        self.hours = Text("", "muted")
        self.hours.hide()
        row.addWidget(self.less)
        row.addWidget(self.hours)
        row.addWidget(self.more)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def show_hours(self, hours: int | None) -> None:
        self.hours.set_text("" if hours is None else tf("{n} 小时", n=hours))
        self.hours.setVisible(hours is not None)


class FishingPage(Page):
    interval = 1000

    def __init__(self, parent=None):
        super().__init__("shellFishing", "自动钓鱼", "", parent)
        keys = _keys()
        self.banner = self.set_hero(LakeHero("钓到你按停止"))
        self.stop_at = self.banner.add_chip(Segmented(keys.STOP_CHOICES))
        self.stop_at.changed.connect(self._pick_stop)
        self.hour_steps = self.banner.add_chip(HourSteps(self._step_hours))
        self.tip = self.banner.add_chip(InfoTip())
        self.tip.set_hint(
            "\n".join(
                t(line)
                for line in (
                    "从主页、码头或钓鱼场景都能开始",
                    "钓鱼时也能改设置，这条鱼钓完就照新的",
                    "只看画面，不改游戏",
                    "卡住会自己恢复接着钓",
                    "上锁的鱼永远不卖",
                )
            )
        )
        self.dex = self.banner.add_chip(ChipButton("自动补图鉴", "book-open", checkable=True))
        attach_hint(
            self.dex,
            "\n".join(
                t(line)
                for line in (
                    "看图鉴还缺哪些鱼，自己去它们在的钓场钓，缺的都钓到就收竿",
                    "这里缺的钓完了，自动换到下一个还有缺的钓场",
                    "没解锁的钓场去不了，会提醒你，然后留在原来的钓场接着钓",
                    "时间到或背包满了照样会停",
                )
            ),
        )
        self.dex.toggled.connect(lambda on: self._save(keys.DEX_KEY, bool(on)))
        self.lacking = self.banner.add_chip(ChipButton("", "book-open"))
        self.where = self.banner.add_chip(ChipButton("桌面分身", "monitor"))
        self.until = self.banner.add_chip(ChipButton("", "clock"))
        self.landed = self.banner.add_chip(ChipButton("", "fish"))
        self.start_box = self.banner.set_start(StartBox("开始钓鱼", self.toggle, self.toggle))
        self.start_button = self.start_box.button
        # Where to fish (Leo 2026-12-09 「每張圖都要釣」): 不换 or one spot.
        strip = self.banner.add_strip((24, 14, 22, 14))
        self.spot = Segmented(keys.SPOT_CHOICES, stretch=True)
        self.spot.changed.connect(lambda name: self._save(keys.SPOT_KEY, name))
        # Leo 12-19 「程式介面要寫 記得先將地圖解鎖」: a locked spot cannot be picked on the game's map.
        attach_hint(
            self.spot,
            t("在哪个钓场钓；不换＝从码头出航就是烟波湖，在钓场开始就留在那里")
            + "\n"
            + t("钓场要先在游戏里解锁才能选（没解锁的钓场工具也去不了）"),
        )
        strip.addWidget(self.spot)

        self.rods = RodCard(self._config, self._save)
        rules = Card()
        column = vbox(rules, (18, 8, 18, 12), 0)
        pair, sides = hold(StepRow, least=(205, 205), share=(1.0, 1.0), spacing=24)
        left, right = QWidget(), QWidget()
        lefts, rights = vbox(left), vbox(right)
        sides.addWidget(left)
        sides.addWidget(right)
        column.addWidget(pair)
        column.addStretch(1)
        self.rows: dict[str, SwitchRow] = {}

        def add(layout, key, title, icon_name, hint, line=True) -> None:
            self.rows[key] = SwitchRow(
                title,
                lambda: bool((self._config() or {}).get(key, False)),
                lambda on: self._save(key, on),
                hint,
                line=line,
                icon_name=icon_name,
            )
            layout.addWidget(self.rows[key])

        # Leo 12-10: options like the injection tool he showed (清背包, 鱼饵).
        add(
            lefts,
            keys.SELL_KEY,
            "背包满了先卖鱼",
            "coins",
            "背包满了先把一般鱼卖掉再继续钓（稀有、传说鱼看下面的开关；上锁的鱼永远不卖）；关掉就停在那里",
            line=False,
        )
        add(
            rights,
            keys.SELL_RARE_KEY,
            "也卖稀有鱼",
            "gem",
            "卖鱼时一般鱼之外也卖没上锁的稀有鱼（两颗蓝贝壳）",
            line=False,
        )
        # Leo 12-10 「傳說魚也可能是會滿出來的 你應該開放讓用戶選擇」「且上鎖的不要去動就好」.
        add(
            lefts,
            keys.SELL_LEGEND_KEY,
            "也卖传说鱼",
            "star",
            "卖鱼时也卖没上锁的传说鱼（三颗彩色贝壳，美人鱼也是传说）；想留的鱼先在游戏里上锁",
        )
        add(rights, keys.CLEAR_FIRST_KEY, "开始前先清背包", "trash-2", "开始钓之前先卖一次鱼（照卖鱼的设置）")
        add(
            lefts,
            keys.BAIT_KEY,
            "自动用鱼饵",
            "sparkles",
            "面鱼饵的效果（上钩快 1 秒，15 分钟）没了就在抛竿前用一份；用完就照常钓",
        )
        add(rights, keys.HOME_KEY, "停下后回主页", "house", "钓完从船上回码头再回主页")
        add(
            lefts,
            keys.NOTIFY_KEY,
            "停下来通知我",
            "bell",
            "自己停下来时（时间到、背包满、卡住）发一个通知",
        )
        # A player via Leo, 2026-12-30.  A chip beside the hours was 「不是很直覺」:
        # a switch like the others, and the banner says what will happen.
        self.power = SwitchRow(
            "时间到就关机",
            self.shuts_down,
            self._pick_shutdown,
            "\n".join(
                t(line)
                for line in (
                    "钓满设好的小时数、停下来后，倒数 60 秒关机，倒数时可以取消",
                    "打开时会自动选「钓几小时」",
                    "背包满、卡住或自己按停止都不关机",
                )
            ),
            icon_name="power",
        )
        lefts.addWidget(self.power)
        # Leo 12-11 「可以設定成自動買魚餌 最大量 最少量」.
        add(
            rights,
            keys.BUY_BAIT_KEY,
            "自动买鱼饵",
            "shopping-cart",
            "\n".join(
                t(line)
                for line in (
                    "面鱼饵少于下面的最少量时，从钓鱼场景的商店用银币（一份 300）买到最多量",
                    "一次最多买 100 份，不够下次再补",
                )
            ),
        )
        self.bait = BaitRange(keys.BAIT_LIMIT)
        self.bait.changed.connect(self._save_bait)
        rights.addWidget(self.bait)
        lefts.addStretch(1)
        rights.addStretch(1)

        cards, row = hold(StepRow, least=(330, 485), share=(1.0, 1.2), spacing=PAGE_GAP)
        row.addWidget(self.rods)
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
        if config is None or config.get(key) == value:
            return
        config[key] = value
        self.refresh()

    def _pick_stop(self, mode: str) -> None:
        """Another way to stop has no hours to shut down after: the switch
        goes off for good, not to come back by itself with the hours."""
        keys = _keys()
        if mode != keys.STOP_HOURS:
            self._save(keys.SHUTDOWN_KEY, False)
        self._save(keys.STOP_KEY, mode)

    def _pick_shutdown(self, on: bool) -> None:
        keys = _keys()
        if on:
            self._save(keys.STOP_KEY, keys.STOP_HOURS)
        self._save(keys.SHUTDOWN_KEY, on)

    def _place_is_clone(self) -> bool:
        """Where it fishes, or will once started."""
        if self.running():
            return False
        return self.remote() is not None or self.start_box.in_clone()

    def shuts_down(self) -> bool:
        """The PC will go off when the hours are up, as it stands.  Never from
        the 桌面分身: the player is using the PC."""
        keys = _keys()
        config = self._config() or {}
        return (
            bool(config.get(keys.SHUTDOWN_KEY, False))
            and keys.stop_mode(config.get(keys.STOP_KEY)) == keys.STOP_HOURS
            and not self._place_is_clone()
        )

    def _save_bait(self, low: int, high: int) -> None:
        keys = _keys()
        self._save(keys.BAIT_MIN_KEY, low)
        self._save(keys.BAIT_MAX_KEY, high)

    def hours(self) -> int:
        return _keys().fish_hours((self._config() or {}).get(_keys().HOURS_KEY))

    def _step_hours(self, by: int) -> None:
        keys = _keys()
        self._save(keys.HOURS_KEY, max(1, min(keys.HOURS_LIMIT, self.hours() + by)))

    # ---- run ------------------------------------------------------------

    def remote(self):
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        if remote is None or remote.name != task.name:
            return None
        return remote

    def running(self) -> bool:
        task = self.task()
        return task is not None and bool(task.enabled) and data.current_task() is task

    def shutdown_left(self) -> int | None:
        """Seconds to the shutdown while the run counts down to it."""
        return getattr(self.task(), "shutdown_left", None) if self.running() else None

    def toggle(self) -> None:
        task = self.task()
        if task is None:
            return
        if self.remote() is not None:
            clone_flow.log_remote_press("stop", "自动钓鱼页")
            clone_flow.remote_control("stop")
        elif self.running():
            if self.shutdown_left() is not None:
                task.cancel_shutdown()
            else:
                actions.stop(task)
        elif self.start_box.in_clone():
            if not data.busy() and not clone_flow.busy_in_clone():
                start_place.start_in_clone(self.window(), task)
        else:
            actions.start(task, self.window(), here=True)
        self.refresh()

    def _show_settings(self, busy: bool, now_at: str = "") -> str:
        """``now_at``: the spot 自动补图鉴 is fishing at."""
        keys = _keys()
        config = self._config() or {}
        mode = keys.stop_mode(config.get(keys.STOP_KEY))
        self.stop_at.set_value(mode)
        spot = str(config.get(keys.SPOT_KEY, keys.NO_SPOT))
        spot = spot if spot in keys.SPOT_CHOICES else keys.NO_SPOT
        dex = bool(config.get(keys.DEX_KEY, False))
        spot = now_at if now_at in keys.SPOT_CHOICES else spot
        self.dex.set_checked_quietly(dex)
        self.spot.set_value(spot)
        # 自动补图鉴 goes to the spots by itself: the player's pick waits.
        if self.spot.isEnabled() == dex:
            fade(self.spot, not dex)
        self.banner.set_spot(0 if dex and not now_at else keys.SPOT_CHOICES.index(spot))
        self.rods.refresh()
        for row in self.rows.values():
            row.refresh()
        # 背包满就停: there is no sale when it fills up.
        sells = mode != keys.STOP_FULL
        if self.rows[keys.SELL_KEY].isEnabled() != sells:
            fade(self.rows[keys.SELL_KEY], sells)
        low, high = keys.FishingTask._bait_limits(SimpleNamespace(config=config))
        self.bait.set_values(low, high)
        self.bait.setVisible(bool(config.get(keys.BUY_BAIT_KEY, False)))
        self.hour_steps.setVisible(mode == keys.STOP_HOURS)
        self.hour_steps.show_hours(self.hours() if busy else None)
        clone = self._place_is_clone()
        self.power.refresh()
        self.power.set_note("在桌面分身里钓不会关机" if clone else "")
        if self.power.toggle.isEnabled() == clone:
            fade(self.power.toggle, not clone)  # the words stay readable: they say why
        return mode

    def refresh(self) -> None:
        keys = _keys()
        task = self.task()
        remote = self.remote()
        running = self.running()
        busy = running or remote is not None
        info = getattr(remote if remote is not None else task, "info", None) or {}
        mode = self._show_settings(busy, str(info.get("图鉴钓场") or "") if busy else "")
        in_clone = self.start_box.in_clone()
        self.start_box.set_busy(busy)
        self.where.setVisible(remote is not None)
        until = str(info.get("收竿") or "") if busy else ""
        goes_off = self.shuts_down()
        self.until.set_text(tf("{time} 收竿并关机" if goes_off else "{time} 收竿", time=until))
        self.until.setVisible(bool(until))
        landed = str(info.get("钓到") or "") if busy else ""
        self.landed.set_text(tf("钓到 {n}", n=t(landed)))
        self.landed.setVisible(bool(landed))
        lacking = info.get("图鉴还缺") if busy else None
        self.lacking.set_text(tf("图鉴还缺 {n} 种", n=lacking))
        names = [t(name) for name in str(info.get("图鉴缺的鱼") or "").split("、") if name]
        self.lacking.set_hint("、".join(names))
        self.lacking.setVisible(lacking is not None)
        left = self.shutdown_left()
        if left is not None:
            self.banner.set_title("秒后自动关机")
            self.banner.set_number(left)
        elif busy:
            self.banner.set_title("正在钓鱼")
            self.banner.set_number(str(info.get("钓鱼") or 0))
        elif mode == keys.STOP_HOURS:
            self.banner.set_title("小时后收竿并关机" if goes_off else "小时后收竿")
            self.banner.set_number(self.hours())
        else:
            if mode == keys.STOP_FULL:
                title = "背包满了就收竿"
            else:
                title = "图鉴补满就收竿" if self.dex.isChecked() else "钓到你按停止"
            self.banner.set_title(title)
            self.banner.set_number(None)
        if left is not None:
            self.start_button.set_label("取消关机")
            self.start_button.set_icon_name("x")
        else:
            self.start_button.set_label("停止" if busy else "开始钓鱼")
            self.start_button.set_icon_name("square" if busy else "play")
        free = actions.can_start() and not (in_clone and clone_flow.busy_in_clone())
        self.start_button.setEnabled(task is not None and (busy or free))
