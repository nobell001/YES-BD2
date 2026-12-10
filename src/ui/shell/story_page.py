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

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QLinearGradient, QPainter
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from src.ui.shell import actions, clone_flow, data, hotkeys, icons, theme
from src.ui.shell.floating import Floating, Panel
from src.ui.shell.page import Page, pill, set_pill
from src.ui.shell.run_confirm import HeroIcon
from src.ui.shell.widgets import Button, Card, IconLabel, Slider, Text, Toggle, card_body, hbox, t, tf, vbox
from src.tasks.main_story import options as story_options
from src.utils import game_status_bar, player_call

TASK = "MainStoryTask"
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


class FeatureCard(Card):
    """One thing it does on one line: tile, title, key chip; the line is its
    hover hint (Leo 2026-12-04 「不需要那麼多小字」)."""

    def __init__(self, icon_name: str, key: str, title: str, line: str):
        super().__init__()
        self._on = False
        row = hbox(self, (16, 12, 16, 12), 10)
        self.tile = Tile(icon_name, 32)
        row.addWidget(self.tile, 0, Qt.AlignVCenter)
        row.addWidget(Text(title, "h3"), 1, Qt.AlignVCenter)
        if key:
            row.addWidget(pill(key), 0, Qt.AlignVCenter)
        self.setToolTip(t(line))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def is_on(self) -> bool:
        return self._on

    def set_on(self, on: bool) -> None:
        if on != self._on:
            self._on = on
            self.tile.set_on(on)
            self.update()

    def edge_colour(self):
        return theme.color("primary" if self._on else "line2")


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


class BarCard(OutlinedCard):
    """「過劇情功能的懸浮視窗可以隱藏嗎」 (Leo 2026-11-17): the capsule on the game
    shows or not.  The capsule's own eye turns this off; here it comes back."""

    def __init__(self, key: str = game_status_bar.STORY_KEY):
        super().__init__()
        self.key = key  # 无限抽抽乐 has its own (game_status_bar.GACHA_KEY)
        row = hbox(self, (16, 14, 16, 14), 12)
        self.tile = Tile("eye", 30)
        row.addWidget(self.tile, 0, Qt.AlignVCenter)
        texts = vbox(None, (0, 0, 0, 0), 2)
        texts.addStretch(1)
        texts.addWidget(Text("游戏上的小条", "h3"))
        self.line = Text("", "card_desc", wrap=True)
        texts.addWidget(self.line)
        texts.addStretch(1)
        row.addLayout(texts, 1)
        self.setToolTip(t("小条右边的眼睛可以把它藏起来"))
        self.toggle = Toggle(game_status_bar.shown(self.key))
        self.toggle.toggled.connect(self._toggled)
        row.addWidget(self.toggle, 0, Qt.AlignVCenter)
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


class StallCard(OutlinedCard):
    """Leo 2026-12-03 「1分鐘開放讓用戶設定30秒到2分鐘」: how long without
    progress before 推剧情 calls (a battle stays at 3 minutes)."""

    def __init__(self):
        super().__init__()
        row = hbox(self, (16, 14, 16, 14), 12)
        row.addWidget(Tile("clock", 30), 0, Qt.AlignVCenter)
        row.addWidget(Text("多久没进展就叫你", "h3"), 1, Qt.AlignVCenter)
        self.setToolTip(t("战斗固定 3 分钟"))
        self.slider = Slider(self)
        self.slider.setRange(player_call.STALL_MIN, player_call.STALL_MAX)
        self.slider.setSingleStep(10)
        self.slider.setSuffix("秒")
        self.slider.setValue(player_call.stall_seconds())
        self.slider.valueChanged.connect(lambda value: player_call.set_stall_seconds(int(value)))
        self.slider.setMinimumWidth(150)
        row.addWidget(self.slider, 0, Qt.AlignVCenter)

    def refresh(self) -> None:
        if self.slider.value() != player_call.stall_seconds():
            self.slider.blockSignals(True)
            self.slider.setValue(player_call.stall_seconds())
            self.slider.blockSignals(False)


class CallSoundCard(OutlinedCard):
    """「讓用戶試聽 調音量」「要不要聲音」: the sound a call plays."""

    def __init__(self):
        super().__init__()
        row = hbox(self, (16, 14, 16, 14), 12)
        self.tile = Tile("volume-2", 30)
        row.addWidget(self.tile, 0, Qt.AlignVCenter)
        row.addWidget(Text("提示音", "h3"), 0, Qt.AlignVCenter)
        self.setToolTip(t("要你出手时响一声"))
        self.slider = Slider(self)
        self.slider.setRange(0, 100)
        self.slider.setSingleStep(5)
        self.slider.setSuffix("%")
        self.slider.setValue(player_call.volume())
        self.slider.valueChanged.connect(self._set)
        self.slider.setMinimumWidth(150)
        row.addWidget(self.slider, 1, Qt.AlignVCenter)
        self.listen = Button("试听", "secondary", "play", "sm", on_click=self.preview)
        row.addWidget(self.listen, 0, Qt.AlignVCenter)
        self.toggle = Toggle(player_call.sound_on())
        self.toggle.toggled.connect(self._toggled)
        row.addWidget(self.toggle, 0, Qt.AlignVCenter)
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
        self.slider.setEnabled(on)
        self.listen.setEnabled(loud)

    def refresh(self) -> None:
        self.toggle.set_checked_quietly(player_call.sound_on())
        if self.slider.value() != player_call.volume():
            self.slider.blockSignals(True)
            self.slider.setValue(player_call.volume())
            self.slider.blockSignals(False)
        self._show()


class CallCardCard(OutlinedCard):
    """「卡片一樣要可以隱藏 然後設定裡可以開回來」: the card's 「不再跳出」 turns it
    off; here it comes back."""

    def __init__(self):
        super().__init__()
        row = hbox(self, (16, 14, 16, 14), 12)
        self.tile = Tile("bell", 30)
        row.addWidget(self.tile, 0, Qt.AlignVCenter)
        texts = vbox(None, (0, 0, 0, 0), 2)
        texts.addStretch(1)  # beside the taller sound card: kept together in the middle
        texts.addWidget(Text("跳出提醒卡片", "h3"))
        self.setToolTip(t("右下角跳出，做完会自己收起"))
        self.line = Text("", "card_desc", wrap=True)
        texts.addWidget(self.line)
        texts.addStretch(1)
        row.addLayout(texts, 1)
        self.toggle = Toggle(player_call.card_on())
        self.toggle.toggled.connect(self._toggled)
        row.addWidget(self.toggle, 0, Qt.AlignVCenter)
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


class ChoiceCard(OutlinedCard):
    """YES-BD2 #119, Leo 2026-12-10 「可以改 但要讓用戶選擇」: a 推剧情 choice
    with its switch (src/tasks/main_story/options.py)."""

    def __init__(self, icon_name: str, title: str, on_line: str, off_line: str, read, write):
        super().__init__()
        self._read, self._write = read, write
        self._lines = (on_line, off_line)
        row = hbox(self, (16, 14, 16, 14), 12)
        row.addWidget(Tile(icon_name, 30), 0, Qt.AlignVCenter)
        texts = vbox(None, (0, 0, 0, 0), 2)
        texts.addStretch(1)
        texts.addWidget(Text(title, "h3"))
        self.line = Text("", "card_desc", wrap=True)
        texts.addWidget(self.line)
        texts.addStretch(1)
        row.addLayout(texts, 1)
        self.toggle = Toggle(read())
        self.toggle.toggled.connect(self._toggled)
        row.addWidget(self.toggle, 0, Qt.AlignVCenter)
        self.refresh()

    def _toggled(self, on: bool) -> None:
        self._write(on)
        self.refresh()

    def refresh(self) -> None:
        on = self._read()
        self.toggle.set_checked_quietly(on)
        self.line.set_text(t(self._lines[0] if on else self._lines[1]))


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

        # Leo 2026-12-04 「過劇情也一樣 要改 不好看」「也不需要那麼多小字」:
        # one hero, one-line cards, the explanations in hover hints.
        hero = HeroCard()
        row = hbox(hero, (26, 22, 26, 22), 16)
        row.addWidget(Tile("scroll-text", 56, hero=True), 0, Qt.AlignVCenter)
        texts = vbox(None, (0, 0, 0, 0), 8)
        texts.addWidget(Text("推剧情", "h1"))
        title_row = hbox(None, (0, 0, 0, 0), 6)
        self.state = pill()
        title_row.addWidget(self.state, 0, Qt.AlignVCenter)
        self.where = pill(t("桌面分身"))
        self.where.hide()
        title_row.addWidget(self.where, 0, Qt.AlignVCenter)
        for name in DIFFICULTIES:
            title_row.addWidget(pill(t(name)), 0, Qt.AlignVCenter)
        title_row.addStretch(1)
        texts.addLayout(title_row)
        self.now = Text("", "card_desc", wrap=True)
        texts.addWidget(self.now)
        row.addLayout(texts, 1)
        # Paused (主页, a shop): 继续 here too, for a capsule the player hid.
        self.resume = Button("继续", "secondary", "play", "lg", on_click=self.toggle_pause)
        self.resume.setVisible(False)
        row.addWidget(self.resume, 0, Qt.AlignVCenter)
        # Leo 2026-11-06: a toggle says its current choice inside the button.
        self.switch = Button("开启推剧情", "primary", "play", "lg", on_click=self.toggle)
        row.addLayout(self._starts(), 0)
        self.body.addWidget(hero)

        self.body.addWidget(_section("它会做"))
        self.features = [FeatureCard(icon, key, title, line) for icon, key, title, line, _steps in DOES]
        self.body.addWidget(_grid(self.features, 4))

        # 要知道: four short chips, the sentence on hover.
        chips = hbox(None, (4, 4, 4, 2), 22)
        for icon_name, title, line in NOTES:
            chip = Chip(icon_name, t(title))
            chip.setToolTip(t(line))
            chips.addWidget(chip)
        chips.addStretch(1)
        self.body.addLayout(chips)

        self.body.addWidget(_section("设定"))
        self.bar_card = BarCard()
        self.call_card = CallCardCard()
        self.stall_card = StallCard()
        self.sound_card = CallSoundCard()
        self.stay_card = stay_card()
        self.next_card = next_card()
        self.body.addWidget(
            _grid(
                [self.bar_card, self.call_card, self.stall_card, self.sound_card, self.stay_card, self.next_card],
                2,
            )
        )
        self.body.addStretch(1)

    def _starts(self):
        """The switch, and 「在桌面分身跑」 under it like 首页's two starts."""
        column = vbox(None, (0, 0, 0, 0), 6)
        column.addStretch(1)
        column.addWidget(self.switch)
        self.start_clone = Button("在桌面分身跑", "secondary", "monitor", on_click=self.start_in_clone)
        self.start_clone.setToolTip(
            t("纯后台执行：游戏在独立的分身窗口里跑，缩小也照跑；你照常用电脑，鼠标键盘不会被抢")
        )
        self.start_clone.setVisible(clone_flow.available())
        column.addWidget(self.start_clone)
        column.addStretch(1)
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
        lit = lit_card(status) if on and not paused else None
        for index, card in enumerate(self.features):
            card.set_on(index == lit)
        self.switch.setEnabled(task is not None and (on or actions.can_start()))
        self.where.setVisible(remote is not None)
        self.start_clone.setVisible(clone_flow.available() and not on)
        self.start_clone.setEnabled(task is not None and actions.can_start() and not clone_flow.busy_in_clone())
