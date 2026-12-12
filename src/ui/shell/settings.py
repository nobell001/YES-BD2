"""设置: colours and language first, then notifications, the game and folders.

Leo (2026-10-03) wanted no old pages here: only what he uses, with 颜色 and
语言 right on the page and notifications limited to Windows ones.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from src.ui.shell import actions, data
from src.ui.shell.page import Page
from src.ui.shell.widgets import (
    Button,
    Card,
    IconLabel,
    IconTile,
    KeyCap,
    OptionSwitch,
    Select,
    Separator,
    Text,
    Toggle,
    hbox,
    shell_buttons,
    t,
    tf,
    vbox,
)
from src.utils import click_jitter, game_sound, game_status_bar, run_notify, tray_mode, wait_settings

# Each language in its own words.  The project's texts are written in
# Simplified Chinese (Traditional is converted); English, Japanese and Korean
# translate the framework's words and whatever the catalogs cover so far.
LANGUAGE_LABELS = {
    "zh_CN": "简体中文",
    "zh_TW": "繁體中文",
    "en_US": "English",
    "ja_JP": "日本語",
    "ko_KR": "한국어",
    "auto": "跟随系统",
}


def _language_enum():
    from ok.ui.qt.common.config import Language

    return {
        "zh_CN": Language.CHINESE_SIMPLIFIED,
        "zh_TW": Language.CHINESE_TRADITIONAL,
        "en_US": Language.ENGLISH,
        "ja_JP": Language.JAPANESE,
        "ko_KR": Language.KOREAN,
        "auto": Language.AUTO,
    }


def language_mode() -> str | None:
    """The saved UI language as a LANGUAGE_LABELS key (None for others)."""
    try:
        from ok.ui.qt.common.config import cfg

        current = cfg.get(cfg.language)
    except Exception:
        return None
    for mode, language in _language_enum().items():
        if language == current:
            return mode
    return None


def set_language_mode(mode: str) -> None:
    from ok.ui.qt.common.config import cfg
    from qfluentwidgets import qconfig

    language = _language_enum().get(mode)
    if language is not None and cfg.get(cfg.language) != language:
        qconfig.set(cfg.language, language)


def _notification_config():
    from ok import og
    from ok.util.GlobalConfig import NOTIFICATION_OPTION_NAME

    global_config = getattr(getattr(og, "executor", None), "global_config", None)
    return global_config.get_config(NOTIFICATION_OPTION_NAME) if global_config else None


def system_notification_on() -> bool:
    from ok.util.GlobalConfig import SYSTEM_NOTIFICATION_ENABLED

    try:
        config = _notification_config()
    except Exception:
        return True
    return bool(config.get(SYSTEM_NOTIFICATION_ENABLED, True)) if config is not None else True


def set_system_notification(on: bool) -> None:
    from ok.util.GlobalConfig import SYSTEM_NOTIFICATION_ENABLED

    config = _notification_config()
    if config is not None:
        config[SYSTEM_NOTIFICATION_ENABLED] = bool(on)


# 移动方式 (Leo 2026-11-06 「設定也要可以設定移動方式」「WASD 和點擊」): the same
# setting as 镜中之战's 「舞台移动方式」, which 末日之书 and 救赎之塔 read too.
MOVE_KEY = "舞台移动方式"
MOVE_LABELS = {"鼠标点击舞台": "点击", "键盘WASD走到舞台": "WASD"}


def _move_options() -> tuple[str, str]:
    from src.tasks.PVPTask import STAGE_MOVE_CLICK, STAGE_MOVE_WASD

    return STAGE_MOVE_CLICK, STAGE_MOVE_WASD


def move_mode() -> str:
    click, wasd = _move_options()
    pvp = data.task_by_class_name("PVPTask")
    try:
        mode = str(pvp.config.get(MOVE_KEY, click)) if pvp is not None else click
    except Exception:
        mode = click
    return mode if mode in (click, wasd) else click


def set_move_mode(mode: str) -> None:
    pvp = data.task_by_class_name("PVPTask")
    if pvp is not None and mode in _move_options():
        pvp.config[MOVE_KEY] = mode


# 游戏版本 (Leo 2026-12-03 「讓用戶選擇」): with 原版 and 独立客户端 both installed
# under the Starter, the player picks which one the tool opens.  Shown only
# when more than one copy is installed.
def game_versions() -> list:
    from src.game_path import installed_games

    try:
        return installed_games()
    except Exception:
        return []


def game_version(installs: list) -> str:
    from src.game_path import get_launch_game_id

    try:
        current = get_launch_game_id()
    except Exception:
        current = ""
    ids = [install.game_id for install in installs]
    return current if current in ids else (ids[0] if ids else "")


def set_game_version(game_id: str) -> None:
    from src.game_path import set_chosen_game_id

    try:
        set_chosen_game_id(game_id)
    except OSError:
        pass


def version_button_text() -> str:
    """原版 / 独立客户端 the tool opens, 「选择」 before any copy is known."""
    from src.game_path import GAME_VERSION_LABELS, chosen_game_id

    try:
        chosen = chosen_game_id()
    except Exception:
        chosen = ""
    if chosen in GAME_VERSION_LABELS:
        return GAME_VERSION_LABELS[chosen]
    installs = game_versions()
    current = game_version(installs)
    return GAME_VERSION_LABELS.get(current, "选择")


# Hairlines between settings rows start under the text, past the icon
# (oink-ui Group, 2026-11-09): row margin 2 + icon 32 + gap 12.
ROW_INDENT = 46


class HubRow(QWidget):
    """Icon, title, one line under it, and a control or an arrow on the right."""

    def __init__(
        self,
        icon_name: str,
        title: str,
        sub: str = "",
        on_click: Callable | None = None,
        control: QWidget | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._on_click = on_click
        layout = hbox(self, (2, 10, 2, 10), 12)
        self.setMinimumHeight(56)
        tile = IconTile(icon_name, 32, 17)
        if on_click is not None and control is None:
            tile.follow_hover(self)
        layout.addWidget(tile)
        texts = vbox(None, (0, 0, 0, 0), 1)
        texts.addWidget(Text(title, "h3"))
        self.sub = Text(sub, "muted", wrap=True)
        self.sub.setVisible(bool(sub))
        texts.addWidget(self.sub)
        layout.addLayout(texts, 1)
        if control is not None:
            layout.addWidget(control)
        elif on_click is not None:
            layout.addWidget(IconLabel("chevron-right", 16, "ink3"))
        if on_click is not None and control is None:
            self.setCursor(Qt.PointingHandCursor)

    def set_sub(self, text: str) -> None:
        self.sub.set_text(text)
        self.sub.setVisible(bool(text))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_click is not None:
            self._on_click()
        super().mouseReleaseEvent(event)


class SettingsPage(Page):
    interval = 3000

    def __init__(self, window):
        super().__init__("shellSettings", "设置", "颜色、语言、通知和工具")
        self._window = window

        look = self._section("外观")
        # 淡紫 / 深色 moved to the sidebar (Leo 2026-11-10 「移出來 放左邊側邊攔」).
        self.language_switch = Select()  # oink-ui Select (2026-11-09)
        for mode, label in LANGUAGE_LABELS.items():
            # Native names stay as written; only 跟随系统 follows the UI language.
            self.language_switch.addItem(t(label) if mode == "auto" else label, userData=mode)
        self.language_switch.setMinimumWidth(150)
        self._show_language()
        self.language_switch.currentIndexChanged.connect(self._language_picked)
        self.language_row = HubRow(
            "languages", "语言", "换了之后重新打开工具才会生效", control=self.language_switch
        )
        look.addWidget(self.language_row)
        look.addWidget(Separator(indent=ROW_INDENT))
        # Player 2026-12-04 (relayed by Leo): off unless the player turns it on.
        self.tray_toggle = Toggle(tray_mode.enabled())
        self.tray_toggle.toggled.connect(self._set_tray)
        look.addWidget(
            HubRow(
                "minus",
                "最小化到托盘",
                "最小化时收进右下角托盘、不占任务栏，点一下图标就打开；桌面分身窗口也一样，分身照样继续跑",
                control=self.tray_toggle,
            )
        )

        notify = self._section("通知")
        self.notify_toggle = Toggle(system_notification_on())
        self.notify_toggle.toggled.connect(set_system_notification)
        notify.addWidget(
            HubRow(
                "bell",
                "系统通知",
                "跑完、出错时在 Windows 右下角跳出通知",
                control=self.notify_toggle,
            )
        )
        notify.addWidget(Separator(indent=ROW_INDENT))
        self._build_wechat(notify)

        self._build_hotkeys()

        game = self._section("游戏")
        # Always here (Leo 2026-12-03): opens the 原版 / 独立客户端 card, which
        # finds each copy's folder and lets the player point at another.
        self.version_switch = None
        self.version_button = Button(
            version_button_text(), "secondary", "gamepad-2", on_click=self._pick_version
        )
        game.addWidget(
            HubRow(
                "gamepad-2",
                "游戏版本",
                "原版或独立客户端：选工具要打开哪一个、游戏装在哪里；已经开着的就直接用",
                control=self.version_button,
            )
        )
        game.addWidget(Separator(indent=ROW_INDENT))
        login = data.task_by_class_name("AutoLoginTask")
        self.login_toggle = None
        if login is not None:
            self.login_toggle = Toggle(bool(getattr(login, "enabled", False)))
            self.login_toggle.toggled.connect(self._set_login)
            game.addWidget(
                HubRow(
                    "log-in",
                    "自动登录游戏",
                    "游戏开着但还在登录画面时，自动点进主页",
                    control=self.login_toggle,
                )
            )
            game.addWidget(Separator(indent=ROW_INDENT))
        self.move_switch = OptionSwitch(*_move_options(), move_mode(), labels=MOVE_LABELS)
        self.move_switch.changed.connect(set_move_mode)
        game.addWidget(
            HubRow(
                "mouse",
                "移动方式",
                "镜中之战、末日之书、救赎之塔走到战斗点的方式，跟游戏里的设定一样",
                control=self.move_switch,
            )
        )
        game.addWidget(Separator(indent=ROW_INDENT))
        # Leo 2026-10-09: the player chooses; off unless ticked here.
        self.mute_toggle = Toggle(game_sound.enabled())
        self.mute_toggle.toggled.connect(game_sound.set_enabled)
        game.addWidget(
            HubRow(
                "volume-x",
                "跑的时候游戏静音",
                "开跑时关掉游戏声音，跑完恢复",
                control=self.mute_toggle,
            )
        )
        game.addWidget(Separator(indent=ROW_INDENT))
        # Leo 2026-12-11: the player chooses; off unless turned on here
        # (src/utils/click_jitter.py).
        self.jitter_toggle = Toggle(click_jitter.enabled())
        self.jitter_toggle.toggled.connect(click_jitter.set_enabled)
        game.addWidget(
            HubRow(
                "crosshair",
                "点击随机偏移和延迟",
                "每次点击在按钮范围内随机偏 3~5 像素、早晚差 10~30 毫秒；没点到就改点原位置",
                control=self.jitter_toggle,
            )
        )
        game.addWidget(Separator(indent=ROW_INDENT))
        # YES-BD2 #60 (Leo 2026-10-28): off unless the player turns it on;
        # read every half second, so turning it off mid-run hides it at once.
        self.status_bar_toggle = Toggle(game_status_bar.enabled())
        self.status_bar_toggle.toggled.connect(game_status_bar.set_enabled)
        self.status_bar_row = HubRow(
            "pin",
            "游戏里显示执行状态",
            "跑的时候在游戏画面上方显示进度，不挡点击、不影响辨识",
            control=self.status_bar_toggle,
        )
        game.addWidget(self.status_bar_row)
        game.addWidget(Separator(indent=ROW_INDENT))
        # YES-BD2 #56 (2026-10-26): the player sets how long opening the game
        # and logging in may take, and how often to try again.
        self.wait_row = HubRow(
            "clock",
            "网络慢时的等待",
            self._waits_text(),
            control=Button("设定", "secondary", size="sm", on_click=self._set_waits),
        )
        game.addWidget(self.wait_row)
        game.addWidget(Separator(indent=ROW_INDENT))
        home_task = data.task_by_name("回到主页")
        if home_task is not None:
            self.home_button = Button(
                "执行",
                "secondary",
                "play",
                size="sm",
                on_click=lambda: actions.start(home_task, self.window()),
            )
            game.addWidget(
                HubRow(
                    "undo-2",
                    "回到主页",
                    "关掉弹窗、按返回，把游戏带回主页（卡住时用）",
                    control=self.home_button,
                )
            )
        else:
            self.home_button = None
            if game.count():
                game.takeAt(game.count() - 1).widget().deleteLater()

        self._build_clone()

        tools = self._section("资料夹")
        tools.addWidget(
            HubRow(
                "scroll-text",
                "日志资料夹",
                "出问题时把这里的档案传给开发者",
                on_click=actions.open_logs,
            )
        )
        tools.addWidget(Separator(indent=ROW_INDENT))
        tools.addWidget(
            HubRow(
                "image",
                "截图资料夹",
                "结算页的图和诊断截图都在这里",
                on_click=lambda: actions.open_folder("screenshots"),
            )
        )
        self.body.addStretch(1)

    def _build_wechat(self, column) -> None:
        """跑完通知 (src/utils/run_notify.py, Leo 2026-10-22): off by default; 设定
        opens the steps to get a Server酱 SendKey."""
        self.wechat_toggle = Toggle(self._wechat_on())
        self.wechat_toggle.toggled.connect(self._set_wechat)
        self.wechat_setup = Button("设定", "secondary", size="sm", on_click=self._setup_wechat)
        controls = QWidget()
        row = hbox(controls, (0, 0, 0, 0), 10)
        row.addWidget(self.wechat_setup)
        row.addWidget(self.wechat_toggle)
        self.wechat_row = HubRow("send", "跑完发到微信", "", control=controls)
        column.addWidget(self.wechat_row)
        self._show_wechat()

    @staticmethod
    def _wechat_on() -> bool:
        return run_notify.enabled() and run_notify.valid(run_notify.sendkey())

    def _show_wechat(self) -> None:
        key = run_notify.sendkey()
        if not run_notify.valid(key):
            self.wechat_row.set_sub("一键完成日常跑完，把结果发到你自己的微信")
            return
        at, error = run_notify.last_result()
        parts = [f"SendKey {run_notify.masked(key)}"]
        if at is not None:
            from datetime import datetime

            when = datetime.fromtimestamp(at).strftime("%m/%d %H:%M")
            if error:
                parts.append(tf("{when} 没送出：{why}", when=when, why=t(error)))
            else:
                parts.append(tf("{when} 已送达", when=when))
        self.wechat_row.set_sub(" · ".join(parts))

    def _set_wechat(self, on: bool) -> None:
        if on and not run_notify.valid(run_notify.sendkey()):
            if not self._setup_wechat():
                self.wechat_toggle.set_checked_quietly(False)
            return
        run_notify.set_enabled(on)
        self._show_wechat()

    def _setup_wechat(self) -> bool:
        from src.ui.shell import run_notify_dialog

        key = run_notify_dialog.ask(self.window(), run_notify.sendkey())
        if key is None:
            return False
        run_notify.set_sendkey(key)
        run_notify.set_enabled(True)
        self.wechat_toggle.set_checked_quietly(True)
        self._show_wechat()
        return True

    def _build_hotkeys(self) -> None:
        """暂停、停止两个键（Leo 2026-10-09，F6~F12，不能重复；
        2026-10-20 可选「无」关掉）。"""
        from src.ui.shell import hotkeys

        column = self._section("快捷键")
        subs = {
            hotkeys.PAUSE: "跑的时候按一下暂停，再按一下继续",
            hotkeys.STOP: "跑的时候按一下停止",
        }
        icons = {hotkeys.PAUSE: "pause", hotkeys.STOP: "square"}
        self.hotkey_boxes: dict[str, KeyCap] = {}
        current = hotkeys.keys()
        for index, action in enumerate(hotkeys.ACTIONS):
            if index:
                column.addWidget(Separator(indent=ROW_INDENT))
            # A key cap with a menu (oink-ui Kbd, Leo 2026-11-09).
            box = KeyCap(hotkeys.OPTIONS, current[action])
            box.changed.connect(lambda key, action=action: self._hotkey_picked(action, key))
            self.hotkey_boxes[action] = box
            row = HubRow(icons[action], hotkeys.LABELS[action], subs[action], control=box)
            column.addWidget(row)
        hotkeys.on_changed(self._show_hotkeys)

    def _hotkey_picked(self, action: str, key: str) -> None:
        from src.ui.shell import hotkeys

        hotkeys.set_key(action, key)
        self._show_hotkeys()

    def _show_hotkeys(self) -> None:
        from src.ui.shell import hotkeys

        current = hotkeys.keys()
        for action, box in getattr(self, "hotkey_boxes", {}).items():
            box.set_value(current[action])

    def _build_clone(self) -> None:
        """Only 还原 lives here; 桌面分身 itself starts from 首页 (Leo, 2026-10-03)."""
        from src.utils import clone_desktop

        self._clone = clone_desktop
        self.clone_section = Text("桌面分身", "eyebrow")
        self.body.addWidget(self.clone_section)
        self.clone_card = Card()
        column = vbox(self.clone_card, (16, 8, 16, 8), 0)
        self.body.addWidget(self.clone_card)
        column.addWidget(
            HubRow(
                "rotate-ccw",
                "还原桌面分身",
                "把第一次设定改的 Windows 设定全部改回去",
                control=Button(
                    "还原", "secondary", "rotate-ccw", size="sm", on_click=self._clone_undo
                ),
            )
        )
        self._refresh_clone()

    def _refresh_clone(self) -> None:
        clone = self._clone
        show = clone.supported() and clone.ready() and not clone.in_clone()
        self.clone_section.setVisible(show)
        self.clone_card.setVisible(show)

    def _clone_undo(self) -> None:
        from qfluentwidgets import MessageBox

        box = MessageBox(
            t("还原桌面分身"),
            t("要把桌面分身的设定改回去吗？分身里的游戏和工具会被关掉。"),
            self.window(),
        )
        box.yesButton.setText(t("还原"))
        box.cancelButton.setText(t("取消"))
        shell_buttons(box)
        if box.exec():
            self._clone.run_setup(undo=True)

    def _section(self, title: str):
        self.body.addWidget(Text(title, "eyebrow"))
        card = Card()
        column = vbox(card, (16, 8, 16, 8), 0)
        self.body.addWidget(card)
        return column

    def _show_language(self) -> None:
        index = list(LANGUAGE_LABELS).index(language_mode() or "auto")
        if self.language_switch.currentIndex() != index:
            self.language_switch.blockSignals(True)
            self.language_switch.setCurrentIndex(index)
            self.language_switch.blockSignals(False)

    def _language_picked(self, index: int) -> None:
        modes = list(LANGUAGE_LABELS)
        if 0 <= index < len(modes):
            set_language_mode(modes[index])
            self._offer_relaunch()

    def _offer_relaunch(self) -> None:
        """A language only loads at start: offer to reopen the tool now."""
        from qfluentwidgets import MessageBox

        if data.busy():
            self.language_row.set_sub("正在跑，跑完后重新打开工具就会换成新语言")
            return
        box = MessageBox(t("换语言"), t("要现在重新打开工具吗？"), self.window())
        box.yesButton.setText(t("现在重开"))
        box.cancelButton.setText(t("等一下"))
        shell_buttons(box)
        if box.exec():
            from src.ui.shell.relaunch import relaunch

            app = getattr(data.og(), "app", None)
            if app is None or not relaunch(app):
                self.language_row.set_sub("没办法自动重开，请自己关掉工具再打开")

    def _set_waits(self) -> None:
        from src.ui.shell import wait_settings_dialog

        if wait_settings_dialog.ask(self.window()):
            self.wait_row.set_sub(self._waits_text())

    @staticmethod
    def _waits_text() -> str:
        return tf(
            "打开游戏 {start} 秒 · 登录 {login} 秒",
            start=wait_settings.get(wait_settings.START_TIMEOUT),
            login=wait_settings.get(wait_settings.LOGIN_HOME_WAIT),
        )

    @staticmethod
    def _set_tray(on: bool) -> None:
        from src.ui.shell import tray

        tray_mode.set_enabled(on)
        tray.apply_now()

    def _set_login(self, on: bool) -> None:
        login = data.task_by_class_name("AutoLoginTask")
        if login is None:
            return
        if on:
            import threading

            threading.Thread(target=login.enable, name="TaskEnable", daemon=True).start()
        else:
            login.disable()

    def _pick_version(self) -> None:
        from src.ui.shell import game_version_picker

        game_version_picker.ask(
            self.window(), lambda _saved: self.version_button.setText(t(version_button_text()))
        )

    def refresh(self) -> None:
        self._show_language()
        self.notify_toggle.set_checked_quietly(system_notification_on())
        self.mute_toggle.set_checked_quietly(game_sound.enabled())
        self.jitter_toggle.set_checked_quietly(click_jitter.enabled())
        self.tray_toggle.set_checked_quietly(tray_mode.enabled())
        self.status_bar_toggle.set_checked_quietly(game_status_bar.enabled())
        self.move_switch.set_value(move_mode(), quiet=True)
        self.version_button.setText(t(version_button_text()))
        self.wait_row.set_sub(self._waits_text())
        self.wechat_toggle.set_checked_quietly(self._wechat_on())
        self._show_wechat()
        login = data.task_by_class_name("AutoLoginTask")
        if self.login_toggle is not None and login is not None:
            self.login_toggle.set_checked_quietly(bool(getattr(login, "enabled", False)))
        if self.home_button is not None:
            self.home_button.setEnabled(actions.can_start())
        self._show_hotkeys()
        self._refresh_clone()
