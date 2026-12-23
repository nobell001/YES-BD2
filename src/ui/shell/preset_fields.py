"""Which preset team goes in before a battle: the picture in front of its
name, the name, and a line saying what a battle will get.  推剧情 and
活动每日战斗 each keep their own choice (Leo 2026-12-22 「活动每日战斗也可以加入
切预设队伍的功能」), so the fields read and write through a ``PresetStore``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLineEdit, QWidget

from src.tasks import event_battle_preset as event_preset
from src.tasks.main_story import preset_icons
from src.tasks.main_story.options import PRESET_NAME_MAX
from src.ui.shell.preset_icon_picker import IconPicker, IconTile
from src.ui.shell.preset_icon_picker import describe as picker_describe
from src.ui.shell.widgets import OptionRow, Text, Toggle, attach_hint, fade, hbox, t, tf, vbox


@dataclass
class PresetStore:
    on: Callable[[], bool]
    name: Callable[[], str]
    set_name: Callable[[str], None]
    icon: Callable[[], tuple[int, str]]
    set_icon: Callable[[int, str], None]


def target(name: str, number: int, color: str) -> str:
    """「ap推图」, 第3组, 第一组 or 「ap推图」（图示 5 · 蓝）: what the battle will get."""
    if name.isdigit():
        return tf("从上数第 {n} 组", n=int(name))
    if not name:
        if number:
            return tf("名字前是{icon}的第一组", icon=picker_describe(number, color))
        return t("第一组")
    if number:
        return f"「{name}」（{picker_describe(number, color)}）"
    return f"「{name}」"


class PresetFields(QWidget):
    def __init__(self, store: PresetStore, changed: Callable[[], None], parent=None):
        super().__init__(parent)
        self.store, self._changed = store, changed
        inner = vbox(self, (0, 2, 0, 0), 8)
        row = hbox(None, (0, 0, 0, 0), 12)
        self.icon_tile = IconTile(0, "", 46, self._open_picker)
        row.addWidget(self.icon_tile, 0, Qt.AlignVCenter)
        well = QFrame(self)
        well.setProperty("stepper", True)
        well.setAttribute(Qt.WA_StyledBackground, True)
        well.setFixedHeight(40)
        edit_row = hbox(well, (12, 0, 12, 0), 0)
        self.edit = QLineEdit(well)
        self.edit.setObjectName("stepperEdit")
        self.edit.setAlignment(Qt.AlignCenter)
        self.edit.setFrame(False)
        self.edit.setMaxLength(PRESET_NAME_MAX)
        # Leo 2026-12-22 「對話框裡面要提示 要打隊伍名稱」.
        self.edit.setPlaceholderText(t("输入队伍名称"))
        self.edit.setFocusPolicy(Qt.ClickFocus)
        self.edit.setText(store.name())
        self.edit.editingFinished.connect(self._named)
        edit_row.addWidget(self.edit, 1)
        row.addWidget(well, 1)
        inner.addLayout(row)
        self.target_line = Text("", "muted", elide=True)
        inner.addWidget(self.target_line)

    def _open_picker(self) -> None:
        if not self.store.on():
            return
        number, color = self.store.icon()
        IconPicker(number, color, self._picked, self.window()).show_below(self.icon_tile)

    def _picked(self, number: int, color: str) -> None:
        self.store.set_icon(number, color)
        self._changed()

    def _named(self) -> None:
        self.store.set_name(self.edit.text())
        self._changed()

    def target(self) -> str:
        return target(self.store.name(), *self.store.icon())

    def refresh(self) -> None:
        if not self.edit.hasFocus():
            self.edit.setText(self.store.name())
        number, color = self.store.icon()
        self.icon_tile.set_icon(number, color)
        attach_hint(self.icon_tile, t("选图示") + " · " + picker_describe(number, color))
        self.target_line.set_text(tf("会换成 {name}", name=self.target()))


class EventPresetPanel(QWidget):
    """活动每日战斗's 「战斗前换回预设队伍」 among its settings on 今天: the
    switch, and the preset under it once it is on."""

    def __init__(self, task, parent=None, on_change: Callable[[str], None] | None = None):
        super().__init__(parent)
        self.task = task
        self._on_change = on_change
        column = vbox(self, (0, 0, 0, 0), 0)
        hint = (getattr(task, "config_description", None) or {}).get(event_preset.PRESET_ON_KEY, "")
        self.toggle = Toggle(self._on())
        self.toggle.toggled.connect(self._toggled)
        column.addWidget(OptionRow(event_preset.PRESET_ON_KEY, self.toggle, t(hint)))
        self.fields = PresetFields(
            PresetStore(self._on, self._name, self._set_name, self._icon, self._set_icon), self.sync
        )
        self.fields.layout().setContentsMargins(0, 2, 0, 10)
        column.addWidget(self.fields)
        self.sync()

    def _on(self) -> bool:
        return bool(self.task.config.get(event_preset.PRESET_ON_KEY, False))

    def _name(self) -> str:
        value = self.task.config.get(event_preset.PRESET_NAME_KEY, "")
        return str(value or "").strip()[:PRESET_NAME_MAX]

    def _icon(self) -> tuple[int, str]:
        config = self.task.config
        icon = preset_icons.valid_icon(config.get(event_preset.PRESET_ICON_KEY, 0))
        color = config.get(event_preset.PRESET_COLOR_KEY, "")
        return icon, preset_icons.valid_color(color) if icon else ""

    def _write(self, key: str, value) -> None:
        if self.task.config.get(key) == value:
            return
        self.task.config[key] = value
        if self._on_change is not None:
            self._on_change(key)

    def _set_name(self, name: str) -> None:
        self._write(event_preset.PRESET_NAME_KEY, str(name or "").strip()[:PRESET_NAME_MAX])

    def _set_icon(self, number: int, color: str) -> None:
        number = preset_icons.valid_icon(number)
        self._write(event_preset.PRESET_ICON_KEY, number)
        self._write(
            event_preset.PRESET_COLOR_KEY, preset_icons.valid_color(color) if number else ""
        )

    def _toggled(self, on: bool) -> None:
        self._write(event_preset.PRESET_ON_KEY, bool(on))
        self.sync()

    def sync(self) -> None:
        on = self._on()
        self.toggle.set_checked_quietly(on)
        self.fields.setVisible(on)
        self.fields.refresh()
