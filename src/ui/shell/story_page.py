"""推主线: one switch that turns the main-story state on or off.

Leo 2026-11-06: 「這是一個狀態」 (src/tasks/MainStoryTask.py), 「放側邊欄」,
and while it is on 「浮在遊戲上的小條」 (the game status bar, shown for it
whatever 设置 says) carries its 停止.  「也要提醒用戶」: turning it on first
shows what it does and that the player's keyboard and mouse do not stop it.
Leo 2026-11-07 「介面特色用有質感的卡片 shadcn」: the mockup he saw
(/mnt/project-files/main-story-ui/推主線頁-卡片-v1.png): a hero card with the
switch on its right, four 它会做 cards with their key (the one at work lights
up), four 要知道 cards.
Leo 2026-11-17 「桌面分身也要可以跑劇情」: 「在桌面分身跑」 under the switch, the
same start as 首页's (that one only ran 一键日常); a run in the clone shows
here and 停止 here stops it.
Leo 2026-12-03 「提示音要在推劇情設定頁讓用戶試聽 調音量」「卡片一樣要可以隱藏 然後
設定裡可以開回來」: 「需要你时」 holds the call's volume with 试听 and the
「需要你」 card's switch (src/utils/player_call.py).
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QBoxLayout, QFrame, QGridLayout, QLineEdit, QSizePolicy, QWidget

from src.ui.shell import actions, clone_flow, data, hotkeys, icons, theme
from src.ui.shell.floating import Floating, Panel
from src.ui.shell.page import Page, pill, set_pill
from src.ui.shell.preset_icon_picker import IconPicker, IconTile
from src.ui.shell.preset_icon_picker import describe as picker_describe
from src.ui.shell.run_confirm import HeroIcon
from src.ui.shell.widgets import Button, Card, IconLabel, Separator, Slider, Text, Toggle, card_body, hbox, mix, t, tf, vbox
from src.tasks.main_story import options as story_options
from src.utils import game_status_bar, player_call

TASK = "MainStoryTask"
HERO_CORNER = 28
PAIR_MIN_WIDTH = 780  # narrower than this the page's pairs of cards stack
DIFFICULTIES = ("普通", "困难", "超困难")

# What it does (MainStoryTask / main_story/screen.py): icon, key, title, line,
# and the 「状态」 words (screen.Kind values) that light the card.
DOES = (
    ("skip-forward", "F2", "跳过剧情", "剧情、确认框一起按掉", ("跳过对话", "跳过对话确认")),
    ("zap", "", "快速探索", "有捷径就先走", ("快速进行任务", "前往快速探索", "自动进行", "战斗", "奖励")),
    ("map", "E", "自己寻路", "跟着任务走到下一站", ("主线引导", "自动移动中")),
    ("message-square", "F · Enter", "互动、对话", "只在对话时往下按", ("按 F 互动", "对话")),
)
# 「也要提醒用戶」: shown on the page and again before it turns on.
NOTES = (
    ("swords", "战斗你来打", "10 秒没开打才帮你点一次自动；打输会等你重打"),
    ("hand", "要手动的步骤", "停下来等你，做完自己接着跑"),
    ("copy", "被盖住也照跑", "可以看网页、看影片；打字可能会被干扰"),
    ("house", "回主页会暂停", "按小条或这页的「继续」接着跑"),
)


def lit_card(status: str) -> int | None:
    """Which 它会做 card the current step belongs to (None: none of them)."""
    for index, (_icon, _key, _title, _line, steps) in enumerate(DOES):
        if status in steps:
            return index
    return None


class Tile(QWidget):
    """A rounded square with a line icon; filled violet while its card is at work."""

    def __init__(self, icon_name: str, size: int = 34, hero: bool = False, parent=None):
        super().__init__(parent)
        self._icon = icon_name
        self._hero = hero
        self._on = False
        self.setFixedSize(size, size)

    def set_on(self, on: bool) -> None:
        if on != self._on:
            self._on = on
            self.update()

    def set_icon(self, icon_name: str) -> None:
        if icon_name != self._icon:
            self._icon = icon_name
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = box.width() * (0.26 if self._hero else 0.24)
        if self._hero or self._on:
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("primary"))
            fg = theme.color("on_primary")
        else:
            painter.setPen(theme.color("line2"))
            painter.setBrush(theme.color("inset"))
            fg = theme.color("primary")
        painter.drawRoundedRect(box, radius, radius)
        side = box.width() * 0.5
        offset = (self.width() - side) / 2
        icons.paint(painter, QRectF(offset, offset, side, side), self._icon, fg, 1.9)


class OutlinedCard(Card):
    def edge_colour(self):
        return theme.color("line2")


class HeroCard(Card):
    """A page's one big card with a soft violet wash from the top left (Leo
    2026-12-04 「介面可以有點設計感嗎 也不需要那麼多小字」, 「可以看一些組件」:
    the hero block of the admin/SaaS kits he pointed at; one accent colour)."""

    watermark = ""  # an icon name: drawn big and faint behind the card

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        body = card_body(QRectF(self.rect())).adjusted(1, 1, -1, -1)
        corner = float(theme.radius())
        # A diagonal violet wash, strongest top left, gone by two thirds.
        wash = QLinearGradient(body.topLeft(), body.bottomRight())
        wash.setColorAt(0.0, theme.color("primary", 0.16))
        wash.setColorAt(0.65, theme.color("primary", 0.0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(wash)
        painter.drawRoundedRect(body, corner, corner)
        if self.watermark:
            # A big faint picture of the page's own icon low on the right,
            # cut by the card's edge (Leo 2026-12-17's reference: a huge
            # faint figure behind the hero).
            side = body.height() * 1.15
            box = QRectF(body.right() - side * 0.82, body.bottom() - side * 0.78, side, side)
            painter.save()
            clip = QPainterPath()
            clip.addRoundedRect(body, corner, corner)
            painter.setClipPath(clip)
            icons.paint(painter, box, self.watermark, theme.color("primary", 0.07), 1.2)
            painter.restore()


class Chip(QWidget):
    """A small icon + a few words (the page's 要知道, no sentences)."""

    def __init__(self, icon_name: str, text: str):
        super().__init__()
        row = hbox(self, (0, 0, 0, 0), 6)
        row.addWidget(IconLabel(icon_name, 15, "ink3"), 0, Qt.AlignVCenter)
        self.label = Text(text, "muted")
        row.addWidget(self.label, 0, Qt.AlignVCenter)

    def set_text(self, text: str) -> None:
        self.label.set_text(text)

    def text(self) -> str:
        return self.label.text()


class SmallCard(OutlinedCard):
    """One setting on one line: icon, a short name, its control."""

    def __init__(self, icon_name: str, title: str, control: QWidget, unit: str = ""):
        super().__init__()
        row = hbox(self, (16, 12, 16, 12), 10)
        row.addWidget(Tile(icon_name, 30), 0, Qt.AlignVCenter)
        row.addWidget(Text(title, "h3"), 1, Qt.AlignVCenter)
        row.addWidget(control, 0, Qt.AlignVCenter)
        if unit:
            row.addWidget(Text(unit, "muted"), 0, Qt.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)


class Block(QFrame):
    """A rounded area inside a card.  ``fill`` is its colour token (None: no
    fill, a plain section); ``wash`` adds the hero's violet wash; a lit block
    draws a violet edge."""

    def __init__(self, parent=None, wash: bool = False, fill: str | None = "inset", corner: float | None = None):
        super().__init__(parent)
        self._wash = wash
        self._fill = fill
        self._corner = corner
        self._lit = False

    def set_lit(self, on: bool) -> None:
        if on != self._lit:
            self._lit = on
            self.update()

    def paintEvent(self, _event):
        if not (self._fill or self._wash or self._lit):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        body = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)
        corner = float(theme.shape("inset") if self._corner is None else self._corner)
        painter.setPen(QPen(theme.color("primary"), 1.5) if self._lit else Qt.NoPen)
        painter.setBrush(theme.color(self._fill) if self._fill else Qt.NoBrush)
        painter.drawRoundedRect(body, corner, corner)
        if self._wash:
            wash = QLinearGradient(body.topLeft(), body.bottomRight())
            wash.setColorAt(0.0, theme.color("primary", 0.16))
            wash.setColorAt(0.75, theme.color("primary", 0.0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(wash)
            painter.drawRoundedRect(body, corner, corner)


class FeatureCard(QWidget):
    """One thing it does, one stop of the hero's step strip: icon and name,
    its key under the name; the step at work is the white raised one (the
    fishing draft's spot strip, which Leo liked: 「這次就不錯」).  The line
    is its hover hint (Leo 2026-12-04 「不需要那麼多小字」)."""

    HEIGHT = 50
    ICON = 18
    GAP = 8

    def __init__(self, icon_name: str, key: str, title: str, line: str):
        super().__init__()
        self._icon = icon_name
        self._key = key
        self._title = title
        self._on = False
        self.setToolTip(t(line))
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def _fonts(self) -> tuple[QFont, QFont]:
        title, key = QFont(self.font()), QFont(self.font())
        title.setPixelSize(14)
        key.setPixelSize(11)
        return title, key

    def _text_width(self) -> int:
        title, key = self._fonts()
        return max(
            QFontMetrics(title).horizontalAdvance(t(self._title)),
            QFontMetrics(key).horizontalAdvance(t(self._key)),
        )

    def minimumSizeHint(self) -> QSize:
        # Painted by hand, so the layout must be told what the words need.
        return QSize(self.ICON + self.GAP + self._text_width() + 12, self.HEIGHT)

    def sizeHint(self) -> QSize:
        return self.minimumSizeHint()

    def is_on(self) -> bool:
        return self._on

    def set_on(self, on: bool) -> None:
        if on != self._on:
            self._on = on
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._on:
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("card"))
            painter.drawRoundedRect(box, 13, 13)
        ink = theme.color("primary") if self._on else theme.color("ink2")
        title, key = self._fonts()
        title_text = t(self._title)
        key_text = t(self._key)
        icon_side, gap = self.ICON, self.GAP
        text_w = self._text_width()
        x = box.center().x() - (icon_side + gap + text_w) / 2
        icons.paint(painter, QRectF(x, box.center().y() - icon_side / 2, icon_side, icon_side), self._icon, ink, 1.9)
        painter.setPen(ink if self._on else theme.color("ink"))
        painter.setFont(title)
        if key_text:
            painter.drawText(QRectF(x + icon_side + gap, box.top() + 6, text_w + 2, 20), Qt.AlignLeft | Qt.AlignVCenter, title_text)
            painter.setPen(theme.color("ink3"))
            painter.setFont(key)
            painter.drawText(QRectF(x + icon_side + gap, box.top() + 25, text_w + 2, 16), Qt.AlignLeft | Qt.AlignVCenter, key_text)
        else:
            painter.drawText(QRectF(x + icon_side + gap, box.top(), text_w + 2, box.height()), Qt.AlignLeft | Qt.AlignVCenter, title_text)


class _Chip(QWidget):
    """A small round-cornered icon chip in front of a list row (the draft's)."""

    def __init__(self, icon_name: str, side: int = 32):
        super().__init__()
        self._icon = icon_name
        self.setFixedSize(side, side)

    def set_icon(self, icon_name: str) -> None:
        if icon_name != self._icon:
            self._icon = icon_name
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect())
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("accent_soft"))
        painter.drawRoundedRect(box, 10, 10)
        side = box.width() * 0.5
        offset = (box.width() - side) / 2
        icons.paint(painter, QRectF(offset, offset, side, side), self._icon, theme.color("ghost_ink"), 1.9)


class NoteCard(OutlinedCard):
    """One thing to know: small tile, title, one line."""

    def __init__(self, icon_name: str, title: str, line: str):
        super().__init__()
        row = hbox(self, (16, 14, 16, 14), 12)
        row.addWidget(Tile(icon_name, 30), 0, Qt.AlignTop)
        texts = vbox(None, (0, 0, 0, 0), 2)
        texts.addWidget(Text(title, "h3"))
        texts.addWidget(Text(line, "card_desc", wrap=True))
        row.addLayout(texts, 1)


def _switch_row(block: QWidget, icon_name: str, title: str, toggle: Toggle):
    """One row of the switch list: chip, name, switch, and a line under the
    name shown only when there is something to say.  Returns (chip, line)."""
    row = hbox(block, (0, 12, 0, 12), 14)
    chip = _Chip(icon_name)
    row.addWidget(chip, 0, Qt.AlignVCenter)
    texts = vbox(None, (0, 0, 0, 0), 2)
    texts.addWidget(Text(title, "h2"))
    line = Text("", "muted", wrap=True)
    texts.addWidget(line)
    row.addLayout(texts, 1)
    row.addWidget(toggle, 0, Qt.AlignVCenter)
    return chip, line


class BarCard(Block):
    """「過劇情功能的懸浮視窗可以隱藏嗎」 (Leo 2026-11-17): the capsule on the game
    shows or not.  The capsule's own eye turns this off; here it comes back."""

    def __init__(self, key: str = game_status_bar.STORY_KEY):
        super().__init__(fill=None)
        self.key = key  # 无限抽抽乐 has its own (game_status_bar.GACHA_KEY)
        self.toggle = Toggle(game_status_bar.shown(self.key))
        self.toggle.toggled.connect(self._toggled)
        self.tile, self.line = _switch_row(self, "eye", "游戏上的小条", self.toggle)
        self.setToolTip(t("小条右边的眼睛可以把它藏起来"))
        self.refresh()

    def _toggled(self, on: bool) -> None:
        if self.key == game_status_bar.STORY_KEY:
            game_status_bar.set_story_shown(on)
        else:
            game_status_bar.set_shown(self.key, on)
        self.refresh()

    def refresh(self) -> None:
        on = game_status_bar.shown(self.key)
        self.toggle.set_checked_quietly(on)
        self.tile.set_icon("eye" if on else "eye-off")
        self.line.setVisible(not on)  # only the hidden state needs words
        if on:
            self.line.set_text(t("小条右边的眼睛可以把它藏起来"))
            return
        key = hotkeys.keys().get(hotkeys.STOP, hotkeys.NONE)
        self.line.set_text(
            tf("已隐藏：用这页的按钮停止，或按 {key}", key=t(key)) if key != hotkeys.NONE else t("已隐藏：用这页的按钮停止")
        )


def _number_slider(parent: QWidget, low: int, high: int, step: int, unit: str, value: int):
    """A slider whose number is shown big beside its name (the small box hidden)."""
    slider = Slider(parent)
    slider.setRange(low, high)
    slider.setSingleStep(step)
    slider.setSuffix(unit)
    slider.setValue(value)
    slider.box.hide()
    return slider


class _BigNumber(QWidget):
    """A large thin number with its unit after it (「60 秒」, 「80 %」)."""

    def __init__(self, unit: str):
        super().__init__()
        row = hbox(self, (0, 0, 0, 0), 6)
        self.number = Text("", "stat")
        row.addWidget(self.number, 0, Qt.AlignBottom)
        self.unit = Text(unit, "sub")
        self.unit.setContentsMargins(0, 0, 0, 9)  # sits on the number's baseline
        row.addWidget(self.unit, 0, Qt.AlignBottom)
        row.addStretch(1)

    def set_value(self, value) -> None:
        self.number.set_text(str(int(value)))


class StallCard(Block):
    """Leo 2026-12-03 「1分鐘開放讓用戶設定30秒到2分鐘」: how long without
    progress before 推剧情 calls (a battle stays at 3 minutes)."""

    def __init__(self):
        super().__init__(fill=None)
        column = vbox(self, (0, 4, 0, 4), 8)
        head = hbox(None, (0, 0, 0, 0), 10)
        head.addWidget(Text("多久没进展就叫你", "sub"), 1, Qt.AlignBottom)
        self.big = _BigNumber("秒")
        column.addLayout(head)
        column.addWidget(self.big)
        self.setToolTip(t("战斗固定 3 分钟"))
        self.slider = _number_slider(
            self, player_call.STALL_MIN, player_call.STALL_MAX, 10, "秒", player_call.stall_seconds()
        )
        self.slider.valueChanged.connect(self._set)
        column.addWidget(self.slider)
        self.big.set_value(self.slider.value())

    def _set(self, value) -> None:
        player_call.set_stall_seconds(int(value))
        self.big.set_value(value)

    def refresh(self) -> None:
        if self.slider.value() != player_call.stall_seconds():
            self.slider.blockSignals(True)
            self.slider.setValue(player_call.stall_seconds())
            self.slider.blockSignals(False)
        self.big.set_value(self.slider.value())


class CallSoundCard(Block):
    """「讓用戶試聽 調音量」「要不要聲音」: the sound a call plays."""

    def __init__(self):
        super().__init__(fill=None)
        column = vbox(self, (0, 4, 0, 4), 8)
        head = hbox(None, (0, 0, 0, 0), 10)
        self.tile = _Chip("volume-2", 28)
        head.addWidget(Text("提示音", "sub"), 1, Qt.AlignVCenter)
        self.toggle = Toggle(player_call.sound_on())
        self.toggle.toggled.connect(self._toggled)
        head.addWidget(self.toggle, 0, Qt.AlignVCenter)
        column.addLayout(head)
        self.setToolTip(t("要你出手时响一声"))
        middle = hbox(None, (0, 0, 0, 0), 8)
        self.big = _BigNumber("%")
        middle.addWidget(self.big, 1, Qt.AlignBottom)
        self.listen = Button("试听", "secondary", "play", "sm", on_click=self.preview)
        middle.addWidget(self.listen, 0, Qt.AlignBottom)
        column.addLayout(middle)
        self.slider = _number_slider(self, 0, 100, 5, "%", player_call.volume())
        self.slider.valueChanged.connect(self._set)
        column.addWidget(self.slider)
        self._show()

    def _set(self, value) -> None:
        player_call.set_volume(int(value))
        self._show()

    def _toggled(self, on: bool) -> None:
        player_call.set_sound_on(on)
        self._show()

    def preview(self) -> None:
        player_call.play_sound(int(self.slider.value()))

    def _show(self) -> None:
        on = player_call.sound_on()
        loud = on and int(self.slider.value()) > 0
        self.tile.set_icon("volume-2" if loud else "volume-x")
        self.big.set_value(self.slider.value())
        self.big.setEnabled(on)
        self.slider.setEnabled(on)
        self.listen.setEnabled(loud)

    def refresh(self) -> None:
        self.toggle.set_checked_quietly(player_call.sound_on())
        if self.slider.value() != player_call.volume():
            self.slider.blockSignals(True)
            self.slider.setValue(player_call.volume())
            self.slider.blockSignals(False)
        self._show()


class CallCardCard(Block):
    """「卡片一樣要可以隱藏 然後設定裡可以開回來」: the card's 「不再跳出」 turns it
    off; here it comes back."""

    def __init__(self):
        super().__init__(fill=None)
        self.toggle = Toggle(player_call.card_on())
        self.toggle.toggled.connect(self._toggled)
        self.tile, self.line = _switch_row(self, "bell", "跳出提醒卡片", self.toggle)
        self.setToolTip(t("右下角跳出，做完会自己收起"))
        self.refresh()

    def _toggled(self, on: bool) -> None:
        player_call.set_card_on(on)
        self.refresh()

    def refresh(self) -> None:
        on = player_call.card_on()
        self.toggle.set_checked_quietly(on)
        self.tile.set_icon("bell" if on else "eye-off")
        self.line.setVisible(not on)
        self.line.set_text(
            t("右下角跳出，做完会自己收起")
            if on
            else t("已关闭，只剩通知和提示音")
        )


class ChoiceCard(Block):
    """YES-BD2 #119, Leo 2026-12-10 「可以改 但要讓用戶選擇」: a 推剧情 choice
    with its switch (src/tasks/main_story/options.py); one row of the switch
    list, what the switch does now in its hover hint."""

    def __init__(self, icon_name: str, title: str, on_line: str, off_line: str, read, write):
        super().__init__(fill=None)
        self._read, self._write = read, write
        self._lines = (on_line, off_line)
        self.toggle = Toggle(read())
        self.toggle.toggled.connect(self._toggled)
        self.tile, self.line = _switch_row(self, icon_name, title, self.toggle)
        self.line.hide()
        self.refresh()

    def _toggled(self, on: bool) -> None:
        self._write(on)
        self.refresh()

    def refresh(self) -> None:
        on = self._read()
        self.toggle.set_checked_quietly(on)
        self.line.set_text(t(self._lines[0] if on else self._lines[1]))
        self.setToolTip(self.line.full_text())


def stay_card() -> ChoiceCard:
    return ChoiceCard(
        "book-open",
        "打完一个难度按「继续进行」",
        "指南有「继续进行」时按它，留在这张卡带",
        "按「前往游戏卡珍藏集」，再进游戏中的卡带",
        story_options.book_stay,
        story_options.set_book_stay,
    )


def next_card() -> ChoiceCard:
    return ChoiceCard(
        "skip-forward",
        "三个难度打完推下一张卡带",
        "打过的难度不重打，从还没完成的开始",
        "这张卡带打完就停",
        story_options.next_cartridge,
        story_options.set_next_cartridge,
    )


class BigCard(Card):
    """One of the page's white cards under the hero: big corners, no outline,
    an optional title row."""

    def __init__(self, title: str = ""):
        super().__init__(corner=HERO_CORNER)
        self.column = vbox(self, (26, 20, 26, 20), 4)
        if title:
            self.column.addWidget(Text(title, "card_title"))
            self.column.addSpacing(6)


class PresetCard(QWidget):
    """Player via Leo 2026-12-16 (the battle team keeps turning into the C
    panel's first five): 「預設隊伍最好讓用戶在 YES-BD2 的界面就可以先設定好」.
    On: each battle's TURN 1 gets the named preset (main_story/preset.py).

    Lives in the hero's side, over the start buttons (Leo 2026-12-18 「感覺
    很割裂 視覺沒有主體性」): its switch, a white block that shows the preset
    as the game will be asked for it (its picture on the game's dark tile,
    the name large), and under it the name and the picture to set."""

    ON_LINE = "每场开打前在左下「预设」换成{name}，装备也跟着预设换"
    OFF_LINE = "不换，用游戏现在的队伍"

    def __init__(self, parent=None):
        super().__init__(parent)
        column = vbox(self, (0, 0, 0, 0), 12)
        head = hbox(None, (0, 0, 0, 0), 10)
        head.addWidget(Text("战斗前换回预设队伍", "h2"), 1, Qt.AlignVCenter)
        self.toggle = Toggle(story_options.battle_preset_on())
        self.toggle.toggled.connect(self._toggled)
        head.addWidget(self.toggle, 0, Qt.AlignVCenter)
        column.addLayout(head)

        # What the battle will be given.
        self.target_block = Block(self, fill="card", corner=18)
        big = hbox(self.target_block, (16, 14, 16, 14), 14)
        self.target_tile = IconTile(0, "", 58, self._open_picker)
        big.addWidget(self.target_tile, 0, Qt.AlignVCenter)
        named = vbox(None, (0, 0, 0, 0), 2)
        named.addStretch(1)
        named.addWidget(Text("会换成", "eyebrow"))
        self.target_name = Text("", "big", elide=True)
        named.addWidget(self.target_name)
        self.target_note = Text("", "muted", elide=True)
        named.addWidget(self.target_note)
        named.addStretch(1)
        big.addLayout(named, 1)
        column.addWidget(self.target_block)

        row = hbox(None, (0, 0, 0, 0), 10)
        # The name.
        self.name_block = QWidget(self)
        name_column = vbox(self.name_block, (0, 0, 0, 0), 6)
        name_column.addWidget(Text("预设名字", "eyebrow"))
        well = QFrame(self.name_block)
        well.setProperty("stepper", True)
        well.setAttribute(Qt.WA_StyledBackground, True)
        well.setFixedHeight(theme.size("control_md"))
        inner = hbox(well, (12, 0, 12, 0), 0)
        self.edit = QLineEdit(well)
        self.edit.setObjectName("stepperEdit")
        self.edit.setFrame(False)
        self.edit.setMaxLength(story_options.PRESET_NAME_MAX)
        self.edit.setPlaceholderText(t("留空 = 第一组"))
        self.edit.setFocusPolicy(Qt.ClickFocus)
        self.edit.setText(story_options.battle_preset_name())
        self.edit.editingFinished.connect(self._named)
        inner.addWidget(self.edit, 1)
        name_column.addWidget(well)
        row.addWidget(self.name_block, 1)

        # The picture in front of the name.
        self.icon_block = QWidget(self)
        icon_column = vbox(self.icon_block, (0, 0, 0, 0), 6)
        icon_column.addWidget(Text("名字前的图示", "eyebrow"))
        icon_row = hbox(None, (0, 0, 0, 0), 8)
        self.icon_tile = IconTile(0, "", theme.size("control_md"), self._open_picker)
        icon_row.addWidget(self.icon_tile, 0, Qt.AlignVCenter)
        self.icon_button = Button("选图示", "secondary", on_click=self._open_picker)
        icon_row.addWidget(self.icon_button, 0, Qt.AlignVCenter)
        icon_column.addLayout(icon_row)
        row.addWidget(self.icon_block, 0)
        column.addLayout(row)

        self.setToolTip(
            t("游戏会把战斗队伍换成角色面板前五个时用：照游戏里「预设阵形」的名字填，开打前自动选这组并按确认；几组同名时填数字，例如 3 = 从上数第 3 组")
            + "\n"
            + t("选了图示：名字和名字前面的图示都对上的那组才用（填数字时不看图示）")
        )
        self.refresh()

    def _open_picker(self) -> None:
        if not story_options.battle_preset_on():
            return
        number, color = story_options.battle_preset_icon()
        IconPicker(number, color, self._picked, self.window()).show_below(self.icon_tile)

    def _picked(self, number: int, color: str) -> None:
        story_options.set_battle_preset_icon(number, color)
        self.refresh()

    def _toggled(self, on: bool) -> None:
        story_options.set_battle_preset_on(on)
        self.refresh()

    def _named(self) -> None:
        story_options.set_battle_preset_name(self.edit.text())
        self.refresh()

    def refresh(self) -> None:
        on = story_options.battle_preset_on()
        self.toggle.set_checked_quietly(on)
        if not self.edit.hasFocus():
            self.edit.setText(story_options.battle_preset_name())
        name = story_options.battle_preset_name()
        number, color = story_options.battle_preset_icon()
        by_number = name.isdigit()
        self.icon_tile.set_icon(number, color)
        self.icon_tile.setToolTip(picker_describe(number, color))
        self.target_tile.set_icon(0 if by_number else number, color)
        if by_number:
            self.target_name.set_text(tf("第 {n} 组", n=int(name)))
            self.target_note.set_text(t("从上数第几组，不看名字和图示"))
        elif name:
            self.target_name.set_text(name)
            self.target_note.set_text(
                t("名字和图示都要对上") if number else t("游戏里叫这个名字的第一组")
            )
        else:
            self.target_name.set_text(t("第一组"))
            self.target_note.set_text(
                t("名字前是这个图示的第一组") if number else t("预设阵形里最上面那组")
            )
        for block in (self.target_block, self.name_block, self.icon_block):
            block.setEnabled(on)
            effect = block.graphicsEffect()
            if effect is None:
                from PySide6.QtWidgets import QGraphicsOpacityEffect

                effect = QGraphicsOpacityEffect(block)
                block.setGraphicsEffect(effect)
            effect.setOpacity(1.0 if on else 0.45)
        self.toggle.setToolTip(tf(self.ON_LINE, name=self.target()) if on else t(self.OFF_LINE))


    @staticmethod
    def target() -> str:
        """「ap推图」, 第3组, 第一组 or 「ap推图」（图示 5 · 蓝）: what the battle will get."""
        name = story_options.battle_preset_name()
        if name.isdigit():
            return tf("从上数第 {n} 组", n=int(name))
        number, color = story_options.battle_preset_icon()
        if not name:
            if number:
                return tf("名字前是{icon}的第一组", icon=picker_describe(number, color))
            return t("第一组")
        if number:
            return f"「{name}」（{picker_describe(number, color)}）"
        return f"「{name}」"


def _grid(cards, columns: int) -> QWidget:
    host = QWidget()
    grid = QGridLayout(host)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(12)
    for index, card in enumerate(cards):
        grid.addWidget(card, index // columns, index % columns)
    for column in range(columns):
        grid.setColumnStretch(column, 1)
    return host


def _least_width(widget: QWidget) -> int:
    """The narrowest ``widget`` can be without cutting anything off."""
    return max(widget.minimumSizeHint().width(), widget.minimumWidth())


class _Pair:
    """Two parts side by side (3 : 2) that go one above the other when the
    page is too narrow for both.  2K live 2026-12-22: at the tool's smallest
    window (940 px, a 716 px page) the right 80 px of the page were cut off,
    the start button with them, and a page has no sideways scroll."""

    left: QWidget
    right: QWidget

    def _pair(self, left: QWidget, right: QWidget, gap: int = 0) -> None:
        self.left, self.right = left, right
        self._row = hbox(self, (0, 0, 0, 0), gap)
        self._row.addWidget(left, 3)
        self._row.addWidget(right, 2)

    def stacked(self) -> bool:
        return self._row.direction() == QBoxLayout.TopToBottom

    def side_by_side_width(self) -> int:
        """What both parts need side by side, neither cut nor squeezed (the
        layout gives a part its least width before it splits 3 : 2)."""
        left, right = _least_width(self.left), _least_width(self.right)
        edges = self.contentsMargins().left() + self.contentsMargins().right()
        return max(PAIR_MIN_WIDTH, edges + self._row.spacing() + left + right)

    def _least(self, hint: QSize) -> QSize:
        """The size the page keeps for this: the stacked one, so the page may
        shrink below the side-by-side width (and this then stacks)."""
        edges = self.contentsMargins().left() + self.contentsMargins().right()
        return QSize(edges + max(_least_width(self.left), _least_width(self.right)), hint.height())

    def _fit(self) -> None:
        stack = self.width() < self.side_by_side_width()
        if stack != self.stacked():
            self._row.setDirection(QBoxLayout.TopToBottom if stack else QBoxLayout.LeftToRight)
            self.updateGeometry()
            self.update()


class _PairRow(_Pair, QWidget):
    """Two cards under the hero."""

    def __init__(self, left: QWidget, right: QWidget, gap: int):
        super().__init__()
        self._pair(left, right, gap)

    def minimumSizeHint(self) -> QSize:
        return self._least(QWidget.minimumSizeHint(self))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()


class StoryHero(_Pair, Card):
    """The page's one main thing (Leo 2026-12-18 「感覺很割裂 視覺沒有主體性」,
    after the fishing draft he liked, 「這次就不錯」): one big card, the
    picture and the step strip on the left, its right part on the soft
    ground with the battle team and the start buttons."""

    def __init__(self):
        super().__init__(corner=HERO_CORNER)
        self.main = QWidget(self)
        self.side = QWidget(self)
        self._pair(self.main, self.side)

    def minimumSizeHint(self) -> QSize:
        return self._least(Card.minimumSizeHint(self))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        body = card_body(QRectF(self.rect())).adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(body, HERO_CORNER, HERO_CORNER)
        painter.setClipPath(clip)
        # The side's ground: from its own corner to the card's edges, right of
        # the picture or under it.
        corner = self.side.geometry().topLeft()
        ground = QRectF(body)
        if self.stacked():
            ground.setTop(corner.y())
        else:
            ground.setLeft(corner.x())
        painter.fillRect(ground, theme.color("inset"))


class StoryPicture(QWidget):
    """The hero's picture: a violet field with the page's scroll drawn big
    and faint, the state over it and the name large at the bottom."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect())
        corner = 20.0
        # The same picture in both looks: the light look's ink and white.
        deep = mix(theme.color("primary"), QColor(theme.LIGHT["ink"]), 0.35)
        light = mix(theme.color("primary"), QColor(theme.LIGHT["on_primary"]), 0.25)
        fill = QLinearGradient(box.topLeft(), box.bottomRight())
        fill.setColorAt(0.0, light)
        fill.setColorAt(1.0, deep)
        painter.setPen(Qt.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(box, corner, corner)
        clip = QPainterPath()
        clip.addRoundedRect(box, corner, corner)
        painter.setClipPath(clip)
        side = box.height() * 1.25
        icons.paint(
            painter,
            QRectF(box.right() - side * 0.78, box.top() - side * 0.08, side, side),
            "scroll-text",
            QColor(255, 255, 255, 46),
            1.1,
        )


def _on_picture(text: str, size: int, bold: bool = False, alpha: float = 1.0) -> Text:
    """White words on the hero's picture."""
    label = Text(text)
    weight = 700 if bold else 400
    label.setStyleSheet(
        f"color: rgba(255, 255, 255, {alpha:.2f}); font-size: {size}px; font-weight: {weight}; background: transparent;"
    )
    return label



class StartReminder(Floating):
    """「也要提醒用戶」: what changes while 推主线 is on, then 开启 / 取消."""

    PANEL_WIDTH = 460 - 2 * Panel.SHADOW
    MARGIN = 64
    PAD = (24, 20)

    def __init__(self, parent: QWidget | None = None, clone: bool = False):
        super().__init__(parent)
        column = self.column
        head = hbox(None, (0, 0, 0, 0), 12)
        head.addWidget(HeroIcon("scroll-text", 40), 0, Qt.AlignTop)
        titles = vbox(None, (0, 0, 0, 0), 2)
        titles.addWidget(Text("在桌面分身跑" if clone else "开启推剧情", "h2"))
        # The game in a clone just opened is on 主页, where 推剧情 pauses.
        sub = "在分身窗口进到剧情；在主页会先暂停，进去后按继续" if clone else "请先进到剧情的场地或对话里再开"
        titles.addWidget(Text(sub, "sub", wrap=True))
        head.addLayout(titles, 1)
        column.addLayout(head)
        for icon_name, title, line in NOTES:
            row = hbox(None, (0, 0, 0, 0), 10)
            row.addWidget(Tile(icon_name, 26), 0, Qt.AlignTop)
            texts = vbox(None, (0, 0, 0, 0), 1)
            texts.addWidget(Text(title, "h3"))
            texts.addWidget(Text(line, "card_desc", wrap=True))
            row.addLayout(texts, 1)
            column.addLayout(row)
        buttons = hbox(None, (0, 6, 0, 0), 8)
        buttons.addStretch(1)
        buttons.addWidget(Button("取消", "secondary", on_click=self.reject))
        buttons.addWidget(Button("开启", "primary", "play", on_click=self.accept))
        column.addLayout(buttons)

    def mouseReleaseEvent(self, event):
        if not self.panel.geometry().contains(event.position().toPoint()):
            self.reject()
        super().mouseReleaseEvent(event)


def confirm_start(window: QWidget | None, clone: bool = False) -> bool:
    return bool(StartReminder(window, clone).exec())


def _section(text: str) -> Text:
    return Text(text, "eyebrow")


class StoryPage(Page):
    interval = 1000

    def __init__(self, parent=None):
        super().__init__("shellStory", "推剧情", "", parent)
        self.set_sub("选好卡带开启，一路推完")

        # Leo 2026-12-18 「感覺很割裂 視覺沒有主體性」 (after 「介面不要這樣一條一
        # 條」): one big hero holds the page, as in the fishing draft he liked
        # (「這次就不錯」): the picture with the step strip under it on the
        # left; the battle team and the big start on the soft right; under
        # it, two white cards: how it calls you, and the switches as a list.
        hero = StoryHero()
        main = vbox(hero.main, (26, 24, 24, 24), 14)
        picture = StoryPicture(hero.main)
        on_picture = vbox(picture, (24, 20, 24, 22), 6)
        tags = hbox(None, (0, 0, 0, 0), 8)
        self.state = pill()
        tags.addWidget(self.state, 0, Qt.AlignVCenter)
        self.where = pill(t("桌面分身"))
        self.where.hide()
        tags.addWidget(self.where, 0, Qt.AlignVCenter)
        tags.addWidget(_on_picture(" · ".join(t(name) for name in DIFFICULTIES), 13, alpha=0.85), 0, Qt.AlignVCenter)
        tags.addStretch(1)
        on_picture.addLayout(tags)
        on_picture.addStretch(1)
        on_picture.addWidget(_on_picture(t("推剧情"), 40, bold=True))
        self.now = _on_picture("", 14, alpha=0.9)
        self.now.setWordWrap(True)
        on_picture.addWidget(self.now)
        main.addWidget(picture, 1)
        strip = Block(hero.main, fill="inset", corner=18)
        steps = hbox(strip, (6, 6, 6, 6), 4)
        self.features = [FeatureCard(icon, key, title, line) for icon, key, title, line, _steps in DOES]
        for card in self.features:
            steps.addWidget(card, 1)
        main.addWidget(strip)

        side = vbox(hero.side, (26, 26, 26, 24), 14)
        self.preset_card = PresetCard(hero.side)
        side.addWidget(self.preset_card)
        side.addStretch(1)
        # Leo 2026-11-06: a toggle says its current choice inside the button.
        self.switch = Button("开启推剧情", "primary", "play", on_click=self.toggle)
        # Paused (主页, a shop): 继续 here too, for a capsule the player hid.
        self.resume = Button("继续", "secondary", "play", on_click=self.toggle_pause)
        self.resume.setVisible(False)
        side.addLayout(self._starts())
        # 要知道 is on the start reminder; here only as the button's hint.
        self.switch.setToolTip("\n".join(f"{t(title)}：{t(line)}" for _icon, title, line in NOTES))
        self.body.addWidget(hero)

        self.bar_card = BarCard()
        self.call_card = CallCardCard()
        self.stall_card = StallCard()
        self.sound_card = CallSoundCard()
        self.stay_card = stay_card()
        self.next_card = next_card()

        calls = BigCard("需要你的时候")
        numbers = hbox(None, (0, 0, 0, 0), 28)
        numbers.addWidget(self.stall_card, 1)
        numbers.addWidget(self.sound_card, 1)
        calls.column.addLayout(numbers)
        calls.column.addSpacing(6)
        calls.column.addWidget(Separator())
        calls.column.addWidget(self.call_card)
        calls.column.addStretch(1)

        switches = BigCard("跑的时候")
        rows = (self.stay_card, self.next_card, self.bar_card)
        for index, row_card in enumerate(rows):
            if index:
                switches.column.addWidget(Separator())
            switches.column.addWidget(row_card)
        switches.column.addStretch(1)

        self.hero = hero
        self.under = _PairRow(calls, switches, 16)
        self.body.addWidget(self.under)
        self.body.addStretch(1)

    def _starts(self):
        """The big start, 「在桌面分身跑」 under it like 首页's two starts, and
        继续 while paused."""
        column = vbox(None, (0, 0, 0, 0), 8)
        # Taller than the 「lg」 buttons (QWidget's own 「size」 property hides
        # a 「size」 style key, so these use 「tall」).
        self.switch.setProperty("tall", "xl")
        column.addWidget(self.switch)
        self.start_clone = Button("在桌面分身跑", "secondary", "monitor", on_click=self.start_in_clone)
        self.start_clone.setProperty("tall", "xl_second")
        self.resume.setProperty("tall", "xl_second")
        self.start_clone.setToolTip(
            t("纯后台执行：游戏在独立的分身窗口里跑，缩小也照跑；你照常用电脑，鼠标键盘不会被抢")
        )
        self.start_clone.setVisible(clone_flow.available())
        column.addWidget(self.start_clone)
        column.addWidget(self.resume)
        return column

    def task(self):
        return data.task_by_class_name(TASK)

    def remote(self):
        """The 推剧情 run in the 桌面分身 (seen from outside), else None."""
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        if remote is None or remote.name != task.name:
            return None
        return remote

    def running(self) -> bool:
        task = self.task()
        if task is None:
            return False
        return (data.busy() and data.current_task() is task) or self.remote() is not None

    def toggle(self) -> None:
        task = self.task()
        if task is None:
            return
        if self.remote() is not None:
            clone_flow.log_remote_press("stop", "推剧情页")
            clone_flow.remote_control("stop")
        elif self.running():
            actions.stop(task)
        elif confirm_start(self.window()):
            actions.start(task, self.window())
        self.refresh()

    def toggle_pause(self) -> None:
        # The page's 继续 reaches the run in the 桌面分身 too (#567 + #569),
        # the same way 首页's 暂停 does.
        remote = self.remote()
        if remote is not None:
            command = "resume" if remote.paused else "pause"
            clone_flow.log_remote_press(command, "推剧情页")
            clone_flow.remote_control(command)
        else:
            task = self.task()
            if task is not None and self.running():
                actions.toggle_pause(task)
        self.refresh()

    def start_in_clone(self) -> None:
        task = self.task()
        if task is None or data.busy() or clone_flow.busy_in_clone():
            return
        if not clone_flow.ready_to_go():
            # First-time setup and sign-in fixes go through their notes (首页's too).
            clone_flow.ask_and_start(self.window(), task)
        elif confirm_start(self.window(), clone=True):
            clone_flow.open_clone(self.window(), task)
        self.refresh()

    def _set_switch(self, on: bool) -> None:
        self.switch.set_label("停止推剧情" if on else "开启推剧情")
        self.switch.set_kind("danger" if on else "primary")
        self.switch.set_icon_name("square" if on else "play")

    def refresh(self) -> None:
        task = self.task()
        remote = self.remote()
        on = self.running()
        paused = on and bool(getattr(remote or task, "paused", False))
        status = ""
        if remote is not None:
            status = str(remote.info.get("状态") or "")
        elif on:
            try:
                from src.tasks.BaseBD2Task import task_info_snapshot

                status = str(task_info_snapshot(task).get("状态") or "")
            except Exception:
                status = ""
        if on:
            set_pill(self.state, t("已暂停" if paused else "推剧情中"), None if paused else "ok")
            self.now.set_text(t("现在：") + t(status) if status else t("推剧情中"))
        else:
            set_pill(self.state, t("关闭"))
            self.now.set_text(t("先进到剧情的场地或对话里，再按开启"))
        self._set_switch(on)
        self.resume.setVisible(paused)
        self.bar_card.refresh()
        self.stall_card.refresh()
        self.sound_card.refresh()
        self.call_card.refresh()
        self.stay_card.refresh()
        self.next_card.refresh()
        self.preset_card.refresh()
        lit = lit_card(status) if on and not paused else None
        for index, card in enumerate(self.features):
            card.set_on(index == lit)
        self.switch.setEnabled(task is not None and (on or actions.can_start()))
        self.where.setVisible(remote is not None)
        self.start_clone.setVisible(clone_flow.available() and not on)
        self.start_clone.setEnabled(task is not None and actions.can_start() and not clone_flow.busy_in_clone())
