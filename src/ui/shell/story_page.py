"""推剧情: one press turns the main-story state on or off.

Leo 2026-11-06: 「這是一個狀態」 (src/tasks/MainStoryTask.py), 「放側邊欄」,
and while it is on 「浮在遊戲上的小條」 (the game status bar, shown for it
whatever 设置 says) carries its 停止.  Leo 2026-11-17 「桌面分身也要可以跑劇情」:
a run in the clone shows here and 停止 here stops it.  Leo 2026-12-03 「提示音要在
推劇情設定頁讓用戶試聽 調音量」「卡片一樣要可以隱藏 然後設定裡可以開回來」: 「需要你的
时候」 holds the call's volume with 试听 and the reminder card's switch
(src/utils/player_call.py).  Leo 2026-12-22 「開始要按兩下不直覺」: what the
reminder window said before each start (「也要提醒用戶」) stands on the page.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLineEdit, QWidget

from src.tasks.main_story import options as story_options
from src.ui.shell import actions, clone_flow, data, hotkeys, start_place
from src.ui.shell.hero import TALL, BigNumber, ChipButton, Hero, StartBox
from src.ui.shell.page import PAGE_GAP, Page
from src.ui.shell.preset_icon_picker import IconPicker, IconTile
from src.ui.shell.preset_icon_picker import describe as picker_describe
from src.ui.shell.trade_assets import StepRow, hold
from src.ui.shell.widgets import (
    Button,
    Card,
    Heading,
    IconLabel,
    InfoTip,
    Separator,
    Slider,
    SwitchRow,
    Text,
    Toggle,
    attach_hint,
    fade,
    grid_container,
    hbox,
    t,
    tf,
    vbox,
)
from src.utils import game_status_bar, player_call

TASK = "MainStoryTask"

IDLE = "先进到剧情里，再按开始"
CLONE_LINE = "在分身窗口进到剧情；在主页会先暂停，进去后按继续"

# What it does (MainStoryTask / main_story/screen.py): icon, key, title, line,
# and the 「状态」 words (screen.Kind values) that light the card.
DOES = (
    ("skip-forward", "F2", "跳过剧情", "剧情、确认框一起按掉", ("跳过对话", "跳过对话确认")),
    ("zap", "", "快速探索", "有捷径就先走", ("快速进行任务", "前往快速探索", "自动进行", "战斗", "奖励")),
    ("map", "E", "自己寻路", "跟着任务走到下一站", ("主线引导", "自动移动中")),
    ("message-square", "F · Enter", "互动、对话", "只在对话时往下按", ("按 F 互动", "对话")),
)
# 「也要提醒用戶」: on the page, the details behind each.
NOTES = (
    ("swords", "战斗你来打", "10 秒没开打才帮你点一次自动；打输会等你重打"),
    ("hand", "要手动的步骤", "停下来等你，做完自己接着跑"),
    ("monitor", "被盖住也照跑", "可以看网页、看影片；打字可能会被干扰"),
    ("pause", "回主页会暂停", "按小条或这页的「继续」接着跑"),
)


def lit_card(status: str) -> int | None:
    """Which 它会做 card the current step belongs to (None: none of them)."""
    for index, (_icon, _key, _title, _line, steps) in enumerate(DOES):
        if status in steps:
            return index
    return None


class NoteChip(QFrame):
    """One thing to know: an icon and a few words, the rest behind them."""

    def __init__(self, icon_name: str, title: str, line: str, parent=None):
        super().__init__(parent)
        self.setProperty("inset", True)
        row = hbox(self, (12, 11, 12, 11), 10)
        row.addStretch(1)
        row.addWidget(IconLabel(icon_name, 16, "tag_ink"))
        row.addWidget(Text(title, "h3", elide=True))
        row.addStretch(1)
        attach_hint(self, t(line))


class NumberLine(QWidget):
    """A number set by sliding: big and thin at the left with its unit, the
    name (and what belongs to it) over the slider at the right."""

    def __init__(
        self,
        title: str,
        unit: str,
        limits: tuple[int, int, int],
        read: Callable[[], int],
        write: Callable[[int], None],
        hint: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self._read, self._write = read, write
        row = hbox(self, (0, 6, 0, 6), 8)
        value = QWidget()
        value.setFixedWidth(118)
        line = hbox(value, (0, 0, 0, 0), 3)
        self.big = BigNumber(46)
        line.addWidget(self.big, 0, Qt.AlignVCenter)
        self.unit = Text(unit, "muted")
        self.unit.setContentsMargins(0, 0, 0, 9)  # on the number's baseline
        line.addWidget(self.unit, 0, Qt.AlignBottom)
        line.addStretch(1)
        row.addWidget(value)
        column = vbox(None, (0, 0, 0, 0), 2)
        self.head = hbox(None, (0, 0, 0, 0), 4)
        self.head.addWidget(Text(title, "h3"))
        self.head.addWidget(InfoTip(hint))
        self.head.addStretch(1)
        column.addLayout(self.head)
        low, high, step = limits
        self.slider = Slider(self)
        self.slider.setRange(low, high)
        self.slider.setSingleStep(step)
        self.slider.box.hide()
        self.slider.setFixedHeight(26)
        self.slider.track.setFixedHeight(26)
        self.slider.setValue(read())
        self.slider.valueChanged.connect(self._set)
        column.addWidget(self.slider)
        row.addLayout(column, 1)
        self.big.set_value(self.slider.value())

    def _set(self, value) -> None:
        self._write(int(value))
        self.refresh()

    def refresh(self) -> None:
        if self.slider.value() != self._read():
            self.slider.blockSignals(True)
            self.slider.setValue(self._read())
            self.slider.blockSignals(False)
        self.big.set_value(self.slider.value())


class StallCard(NumberLine):
    """Leo 2026-12-03 「1分鐘開放讓用戶設定30秒到2分鐘」: how long without
    progress before 推剧情 calls (a battle stays at 3 minutes)."""

    def __init__(self, parent=None):
        super().__init__(
            "多久没进展就叫你",
            "秒",
            (player_call.STALL_MIN, player_call.STALL_MAX, 10),
            player_call.stall_seconds,
            player_call.set_stall_seconds,
            "战斗固定 3 分钟",
            parent,
        )


class CallSoundCard(NumberLine):
    """「讓用戶試聽 調音量」「要不要聲音」: the sound a call plays."""

    def __init__(self, parent=None):
        super().__init__(
            "提示音",
            "%",
            (0, 100, 5),
            player_call.volume,
            player_call.set_volume,
            "要你出手时响一声",
            parent,
        )
        self.listen = Button("试听", "flat", "volume-2", "sm", on_click=self.preview)
        self.head.addWidget(self.listen)
        self.toggle = Toggle(player_call.sound_on())
        self.toggle.toggled.connect(self._toggled)
        self.head.addSpacing(8)
        self.head.addWidget(self.toggle)
        self.refresh()

    def _toggled(self, on: bool) -> None:
        player_call.set_sound_on(on)
        self.refresh()

    def preview(self) -> None:
        player_call.play_sound(int(self.slider.value()))

    def refresh(self) -> None:
        super().refresh()
        on = player_call.sound_on()
        self.toggle.set_checked_quietly(on)
        fade(self.big, on)
        fade(self.unit, on)
        self.slider.setEnabled(on)
        loud = on and int(self.slider.value()) > 0
        self.listen.setEnabled(loud)
        self.listen.set_icon_name("volume-2" if loud else "volume-x")


class CallCardCard(SwitchRow):
    """「卡片一樣要可以隱藏 然後設定裡可以開回來」: the card's 「不再跳出」 turns it
    off; here it comes back."""

    def __init__(self, parent=None):
        super().__init__(
            "跳出提醒卡片",
            player_call.card_on,
            player_call.set_card_on,
            "右下角跳出，做完会自己收起",
            parent=parent,
        )

    def refresh(self) -> None:
        super().refresh()
        self.set_note("" if player_call.card_on() else "已关闭，只剩通知和提示音")


class BarCard(SwitchRow):
    """「過劇情功能的懸浮視窗可以隱藏嗎」 (Leo 2026-11-17): the capsule on the game
    shows or not.  The capsule's own eye turns this off; here it comes back.
    无限抽抽乐 has its own (game_status_bar.GACHA_KEY)."""

    def __init__(self, key: str = game_status_bar.STORY_KEY, line: bool = True, parent=None):
        self.key = key
        super().__init__(
            "游戏上的小条",
            lambda: game_status_bar.shown(key),
            lambda on: game_status_bar.set_shown(key, on),
            "小条右边的眼睛可以把它藏起来",
            line=line,
            parent=parent,
        )

    def refresh(self) -> None:
        super().refresh()
        if game_status_bar.shown(self.key):
            self.set_note("")
            return
        key = hotkeys.keys().get(hotkeys.STOP, hotkeys.NONE)
        self.set_note(
            tf("已隐藏：用这页的按钮停止，或按 {key}", key=t(key))
            if key != hotkeys.NONE
            else "已隐藏：用这页的按钮停止"
        )


# YES-BD2 #119, Leo 2026-12-10 「可以改 但要讓用戶選擇」: 推剧情 choices
# (src/tasks/main_story/options.py); the ⓘ says what the switch does now.


def stay_card() -> SwitchRow:
    return SwitchRow(
        "打完一个难度按「继续进行」",
        story_options.book_stay,
        story_options.set_book_stay,
        "指南有「继续进行」时按它，留在这张卡带",
        "按「前往游戏卡珍藏集」，再进游戏中的卡带",
        line=False,
    )


def next_card() -> SwitchRow:
    return SwitchRow(
        "三个难度打完推下一张卡带",
        story_options.next_cartridge,
        story_options.set_next_cartridge,
        "打过的难度不重打，从还没完成的开始",
        "这张卡带打完就停",
    )


class PresetCard(Card):
    """Player via Leo 2026-12-16 (the battle team keeps turning into the C
    panel's first five): 「預設隊伍最好讓用戶在 YES-BD2 的界面就可以先設定好」.
    On: each battle's TURN 1 gets the named preset (main_story/preset.py).

    The picture in front of its name, the name, and what a battle will get."""

    ON_LINE = "每场开打前在左下「预设」换成{name}，装备也跟着预设换"
    OFF_LINE = "不换，用游戏现在的队伍"
    HINTS = (
        "游戏会把战斗队伍换成角色面板前五个时用：照游戏里「预设阵形」的名字填，开打前自动选这组并按确认；几组同名时填数字，例如 3 = 从上数第 3 组",
        "选了图示：名字和名字前面的图示都对上的那组才用（填数字时不看图示）",
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        column = vbox(self, (18, 12, 18, 14), 10)
        head = Heading("users-round", "战斗前换回预设队伍", "\n".join(t(x) for x in self.HINTS))
        self.toggle = head.add(Toggle(story_options.battle_preset_on()))
        self.toggle.toggled.connect(self._toggled)
        column.addWidget(head)

        self.block = QWidget(self)
        inner = vbox(self.block, (0, 2, 0, 0), 8)
        row = hbox(None, (0, 0, 0, 0), 12)
        self.icon_tile = IconTile(0, "", 46, self._open_picker)
        row.addWidget(self.icon_tile, 0, Qt.AlignVCenter)
        well = QFrame(self.block)
        well.setProperty("stepper", True)
        well.setAttribute(Qt.WA_StyledBackground, True)
        well.setFixedHeight(40)
        edit_row = hbox(well, (12, 0, 12, 0), 0)
        self.edit = QLineEdit(well)
        self.edit.setObjectName("stepperEdit")
        self.edit.setAlignment(Qt.AlignCenter)
        self.edit.setFrame(False)
        self.edit.setMaxLength(story_options.PRESET_NAME_MAX)
        # Leo 2026-12-22 「對話框裡面要提示 要打隊伍名稱」.
        self.edit.setPlaceholderText(t("输入队伍名称"))
        self.edit.setFocusPolicy(Qt.ClickFocus)
        self.edit.setText(story_options.battle_preset_name())
        self.edit.editingFinished.connect(self._named)
        edit_row.addWidget(self.edit, 1)
        row.addWidget(well, 1)
        inner.addLayout(row)
        self.target_line = Text("", "muted", elide=True)
        inner.addWidget(self.target_line)
        column.addWidget(self.block)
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
        number, color = story_options.battle_preset_icon()
        self.icon_tile.set_icon(number, color)
        attach_hint(self.icon_tile, t("选图示") + " · " + picker_describe(number, color))
        self.target_line.set_text(tf("会换成 {name}", name=self.target()))
        fade(self.block, on)
        attach_hint(self.toggle, tf(self.ON_LINE, name=self.target()) if on else t(self.OFF_LINE))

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


class StoryPage(Page):
    interval = 1000

    def __init__(self, parent=None):
        super().__init__("shellStory", "推剧情", "", parent)
        self.banner = self.set_hero(Hero(IDLE, "story", TALL))
        # What is happening, or how a start in the clone goes.
        self.now = Text("", "sub", wrap=True)
        self.banner.words.insertWidget(2, self.now)
        self.where = self.banner.add_chip(ChipButton("桌面分身", "monitor"))
        self.where.hide()
        self.features = []
        for icon_name, key, title, line, _steps in DOES:
            hint = f"{key} · {t(line)}" if key else t(line)
            self.features.append(self.banner.add_chip(ChipButton(title, icon_name, hint=hint)))
        self.start_box = self.banner.set_start(StartBox("开始推剧情", self.toggle, self.toggle))
        self.switch = self.start_box.button
        # Paused (主页, a shop): 继续 here too, for a capsule the player hid.
        self.resume = self.start_box.add(
            Button("继续", "secondary", "play", on_click=self.toggle_pause)
        )
        self.resume.hide()

        calls = Card()
        column = vbox(calls, (18, 12, 18, 16), 6)
        column.addWidget(Heading("bell", "需要你的时候"))
        self.stall_card = StallCard()
        self.sound_card = CallSoundCard()
        self.call_card = CallCardCard()
        column.addWidget(self.stall_card)
        column.addWidget(self.sound_card)
        column.addSpacing(4)
        column.addWidget(self.call_card)
        column.addWidget(Separator())
        column.addSpacing(6)
        self.notes, grid = grid_container(170, 10, 2)
        for icon_name, title, line in NOTES:
            grid.addWidget(NoteChip(icon_name, title, line))
        column.addWidget(self.notes)
        column.addStretch(1)

        self.preset_card = PresetCard()
        switches = Card()
        column = vbox(switches, (18, 12, 18, 10), 2)
        column.addWidget(Heading("play", "跑的时候"))
        self.stay_card = stay_card()
        self.next_card = next_card()
        self.bar_card = BarCard()
        for row_card in (self.stay_card, self.next_card, self.bar_card):
            column.addWidget(row_card)
        column.addStretch(1)
        right = QWidget()
        stack = vbox(right, (0, 0, 0, 0), PAGE_GAP)
        stack.addWidget(self.preset_card)
        stack.addWidget(switches, 1)

        pair, row = hold(StepRow, least=(390, 390), share=(1.0, 1.0), spacing=PAGE_GAP)
        row.addWidget(calls)
        row.addWidget(right)
        self.body.addWidget(pair)
        self.body.addStretch(1)
        start_place.changes.changed.connect(lambda _place: self.isVisible() and self.refresh())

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
        elif self.start_box.in_clone():
            if not clone_flow.busy_in_clone():
                start_place.start_in_clone(self.window(), task)
        else:
            actions.start(task, self.window(), here=True)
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
        in_clone = self.start_box.in_clone()
        if on:
            self.banner.set_title("已暂停" if paused else "推剧情中")
            self.now.set_text(t("现在：") + t(status) if status else "")
        else:
            self.banner.set_title(IDLE)
            # The game in a clone just opened is on 主页, where 推剧情 pauses.
            self.now.set_text(CLONE_LINE if in_clone else "")
        self.now.setVisible(bool(self.now.full_text()))
        self.switch.set_label("停止推剧情" if on else "开始推剧情")
        self.switch.set_icon_name("square" if on else "play")
        self.start_box.set_busy(on)
        self.resume.setVisible(paused)
        for part in (
            self.bar_card,
            self.stall_card,
            self.sound_card,
            self.call_card,
            self.stay_card,
            self.next_card,
            self.preset_card,
        ):
            part.refresh()
        lit = lit_card(status) if on and not paused else None
        for index, chip in enumerate(self.features):
            chip.set_lit(index == lit)
        ready = on or (actions.can_start() and not (in_clone and clone_flow.busy_in_clone()))
        self.switch.setEnabled(task is not None and ready)
        self.where.setVisible(remote is not None)
