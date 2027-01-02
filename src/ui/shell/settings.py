"""设置: the tool's own banner (version and update), then 游戏 and 工具 side by
side, one line per setting with its explanation behind the ⓘ.

Leo (2026-10-03) wanted no old pages here: only what he uses.  Since his
2026-12-22 design 关于 is part of this page, and all of it fits one window.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGridLayout, QSizePolicy, QWidget

from src.ui.shell import actions, ask_box, data, sound_watch, theme
from src.ui.shell.about_page import AboutHero, LegalCard, LinksCard
from src.ui.shell.game_size_card import GameSizeCard
from src.ui.shell.page import Page
from src.ui.shell.trade_assets import StepRow, hold
from src.ui.shell.widgets import (
    Button,
    Card,
    Heading,
    InfoTip,
    KeyCap,
    Segmented,
    Select,
    Text,
    Toggle,
    attach_hint,
    hbox,
    t,
    tf,
    vbox,
)
from src.utils import (
    click_jitter,
    clone_smooth,
    game_sound,
    game_status_bar,
    run_notify,
    tray_mode,
    wait_settings,
)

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


class SettingRow(QWidget):
    """One setting on one line: its name, ⓘ, and the control at the right.
    ``set_sub`` puts a line under the name when there is something to say
    now (a result, a state)."""

    HEIGHT = 42

    def __init__(
        self, title: str, hint: str, control: QWidget | None, line: bool = True, parent=None
    ):
        super().__init__(parent)
        self._line = line
        self.setMinimumHeight(self.HEIGHT)
        row = hbox(self, (0, 4, 0, 4), 12)
        words = vbox(None, (0, 0, 0, 0), 0)
        words.addStretch(1)
        name = hbox(None, (0, 0, 0, 0), 4)
        self.label = Text(title, "h3", wrap=True, one_line=True)
        self.label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        name.addWidget(self.label)
        self.tip = InfoTip(hint)
        name.addWidget(self.tip)
        name.addStretch(1)
        words.addLayout(name)
        self.sub = Text("", "muted", wrap=True)
        self.sub.hide()
        words.addWidget(self.sub)
        words.addStretch(1)
        row.addLayout(words, 1)
        if control is not None:
            row.addWidget(control, 0, Qt.AlignVCenter)

    def set_sub(self, text: str) -> None:
        self.sub.set_text(text)
        self.sub.setVisible(bool(text))

    def paintEvent(self, _event):
        if self._line:
            QPainter(self).fillRect(QRectF(0, 0, self.width(), 1), theme.color("line"))


class SettingsPage(Page):
    interval = 3000

    def __init__(self, window, sidebar=None):
        super().__init__("shellSettings", "设置", "")
        self._window = window
        self.about = self.set_hero(AboutHero(window, sidebar))

        card = Card()
        halves = vbox(card, (22, 12, 22, 12), 0)
        box, self.columns = hold(StepRow, least=(330, 330), share=(1, 1), spacing=44)
        halves.addWidget(box)
        self.body.addWidget(card)
        self._build_game()
        self._build_tool()
        self.links = LinksCard()
        self.body.addWidget(self.links)
        self.legal = LegalCard()
        self.body.addWidget(self.legal)
        self.body.addStretch(1)

    def _column(self, icon_name: str, title: str):
        side = QWidget()
        column = vbox(side, (0, 0, 0, 0), 0)
        column.addWidget(Heading(icon_name, title))
        column.addSpacing(6)
        self.columns.addWidget(side)
        return column

    def _row(self, column, title: str, hint: str, control: QWidget) -> SettingRow:
        first = column.count() <= 2  # the heading and the air under it
        row = SettingRow(title, hint, control, line=not first)
        column.addWidget(row)
        return row

    def _build_game(self) -> None:
        column = self._column("gamepad-2", "游戏")
        # Always here (Leo 2026-12-03): opens the 原版 / 独立客户端 card, which
        # finds each copy's folder and lets the player point at another.
        self.version_switch = None
        self.version_button = Button(
            version_button_text(), "secondary", "gamepad-2", size="sm", on_click=self._pick_version
        )
        self._row(
            column,
            "游戏版本",
            "原版或独立客户端：选工具要打开哪一个、游戏装在哪里；已经开着的就直接用",
            self.version_button,
        )
        self.game_size = GameSizeCard()
        self.size_row = self._row(
            column, "游戏窗口大小", "游戏开着时，选好大小按「调整」", self.game_size
        )
        self.game_size.said.connect(self.size_row.set_sub)
        click, wasd = _move_options()
        self.move_switch = Segmented((click, wasd), move_mode(), labels=MOVE_LABELS)
        self.move_switch.changed.connect(set_move_mode)
        self._row(
            column,
            "移动方式",
            "镜中之战、末日之书、救赎之塔走到战斗点的方式，跟游戏里的设置一样",
            self.move_switch,
        )
        # YES-BD2 #56 (2026-10-26): the player sets how long opening the game
        # and logging in may take, and how often to try again.
        self.wait_button = Button(
            self._waits_text(), "secondary", "clock", size="sm", on_click=self._set_waits
        )
        self.wait_row = self._row(
            column,
            "网络慢时的等待",
            "打开游戏、登录各等多久。网络或电脑慢、常常等到超时的话调大。"
            "默认值已经偏保守，一般不用改。",
            self.wait_button,
        )
        login = data.task_by_class_name("AutoLoginTask")
        self.login_toggle = None
        if login is not None:
            self.login_toggle = Toggle(bool(getattr(login, "enabled", False)))
            self.login_toggle.toggled.connect(self._set_login)
            self._row(
                column, "自动登录游戏", "游戏开着但还在登录画面时，自动点进主页", self.login_toggle
            )
        # Leo 2026-10-09: the player chooses; off unless ticked here.
        self.mute_toggle = Toggle(game_sound.enabled())
        self.mute_toggle.toggled.connect(sound_watch.set_muted)
        sound_watch.changes.changed.connect(self.mute_toggle.set_checked_quietly)
        self._row(
            column, "跑的时候游戏静音", "每个功能都一样：开跑时关掉游戏声音，跑完恢复", self.mute_toggle
        )
        # YES-BD2 #60 (Leo 2026-10-28): off unless the player turns it on;
        # read every half second, so turning it off mid-run hides it at once.
        self.status_bar_toggle = Toggle(game_status_bar.enabled())
        self.status_bar_toggle.toggled.connect(game_status_bar.set_enabled)
        self.status_bar_row = self._row(
            column,
            "游戏里显示执行状态",
            "跑的时候在游戏画面上方显示进度，不挡点击、不影响辨识",
            self.status_bar_toggle,
        )
        # Leo 2026-12-11: the player chooses; off unless turned on here
        # (src/utils/click_jitter.py).
        self.jitter_toggle = Toggle(click_jitter.enabled())
        self.jitter_toggle.toggled.connect(click_jitter.set_enabled)
        self._row(
            column,
            "点击随机偏移和延迟",
            "每次点击在按钮范围内随机偏 3~5 像素、早晚差 10~30 毫秒；没点到就改点原位置",
            self.jitter_toggle,
        )
        column.addStretch(1)

    def _build_tool(self) -> None:
        column = self._column("settings", "工具")
        # 淡紫 / 深色 is in the sidebar (Leo 2026-11-10 「移出來 放左邊側邊攔」).
        self.language_switch = Select()  # oink-ui Select (2026-11-09)
        for mode, label in LANGUAGE_LABELS.items():
            # Native names stay as written; only 跟随系统 follows the UI language.
            self.language_switch.addItem(t(label) if mode == "auto" else label, userData=mode)
        self.language_switch.setMinimumWidth(150)
        self._show_language()
        self.language_switch.currentIndexChanged.connect(self._language_picked)
        self.language_row = self._row(
            column, "语言", "选好就会马上换，不用重新打开工具", self.language_switch
        )
        self._build_hotkeys(column)
        # Player 2026-12-04 (relayed by Leo): off unless the player turns it on.
        self.tray_toggle = Toggle(tray_mode.enabled())
        self.tray_toggle.toggled.connect(self._set_tray)
        self._row(
            column,
            "最小化到托盘",
            "最小化时收进右下角托盘、不占任务栏，点一下图标就打开；桌面分身窗口也一样，分身照样继续跑",
            self.tray_toggle,
        )
        # Leo 2026-12-24 「桌面分身fps能提升嗎」: off unless turned on.
        self.clone_smooth_toggle = Toggle(clone_smooth.enabled())
        self.clone_smooth_toggle.toggled.connect(clone_smooth.set_enabled)
        self._row(
            column,
            "桌面分身画面更顺",
            "桌面分身窗口看起来卡时再开（有的电脑约 24 fps 变 30 fps，本来就顺的差别不大），下次打开分身时生效",
            self.clone_smooth_toggle,
        )
        self.notify_toggle = Toggle(system_notification_on())
        self.notify_toggle.toggled.connect(set_system_notification)
        self._row(
            column, "系统通知", "跑完、出错时在 Windows 右下角跳出通知", self.notify_toggle
        )
        self._build_wechat(column)
        self._build_buttons(column)
        column.addStretch(1)

    def _build_buttons(self, column) -> None:
        """回到主页, the two folders and 还原桌面分身, two to a row."""
        from src.utils import clone_desktop

        self._clone = clone_desktop
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 10, 0, 0)
        grid.setSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        home_task = data.task_by_name("回到主页")
        self.home_button = None
        if home_task is not None:
            self.home_button = self._button(
                "undo-2",
                "回到主页",
                "关掉弹窗、按返回，把游戏带回主页（卡住时用）",
                lambda: actions.start(home_task, self.window()),
            )
        self.logs_button = self._button(
            "scroll-text", "日志文件夹", "出问题时把这里的文件传给开发者", actions.open_logs
        )
        self.shots_button = self._button(
            "image",
            "截图文件夹",
            "结算页的图和诊断截图都在这里",
            lambda: actions.open_folder("screenshots"),
        )
        # Only 还原 lives here; 桌面分身 itself starts from 今天 (Leo, 2026-10-03).
        self.clone_button = self._button(
            "rotate-ccw",
            "还原桌面分身",
            "把第一次设置改的 Windows 设置全部改回去",
            self._clone_undo,
        )
        buttons = [self.home_button, self.logs_button, self.shots_button, self.clone_button]
        for index, button in enumerate(filter(None, buttons)):
            grid.addWidget(button, index // 2, index % 2)
        column.addWidget(holder)
        self._refresh_clone()

    @staticmethod
    def _button(icon_name: str, title: str, hint: str, on_click) -> Button:
        button = Button(title, "secondary", icon_name, on_click=on_click)
        button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        attach_hint(button, t(hint))
        return button

    def _build_wechat(self, column) -> None:
        """跑完通知 (src/utils/run_notify.py, Leo 2026-10-22): off by default; 设定
        opens the steps to get a Server酱 SendKey."""
        self.wechat_toggle = Toggle(self._wechat_on())
        self.wechat_toggle.toggled.connect(self._set_wechat)
        self.wechat_setup = Button("开始设置", "secondary", size="sm", on_click=self._setup_wechat)
        controls = QWidget()
        row = hbox(controls, (0, 0, 0, 0), 10)
        row.addWidget(self.wechat_setup)
        row.addWidget(self.wechat_toggle)
        self.wechat_row = self._row(
            column, "跑完发到微信", "一键完成日常跑完，把结果发到你自己的微信", controls
        )
        self._show_wechat()

    @staticmethod
    def _wechat_on() -> bool:
        return run_notify.enabled() and run_notify.valid(run_notify.sendkey())

    def _show_wechat(self) -> None:
        key = run_notify.sendkey()
        if not run_notify.valid(key):
            self.wechat_row.set_sub("")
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

    def _build_hotkeys(self, column) -> None:
        """暂停、停止两个键（Leo 2026-10-09，F6~F12，不能重复；
        2026-10-20 可选「无」关掉）。"""
        from src.ui.shell import hotkeys

        subs = {
            hotkeys.PAUSE: "跑的时候按一下暂停，再按一下继续",
            hotkeys.STOP: "跑的时候按一下停止",
        }
        self.hotkey_boxes: dict[str, KeyCap] = {}
        current = hotkeys.keys()
        for action in hotkeys.ACTIONS:
            # A key cap with a menu (oink-ui Kbd, Leo 2026-11-09).
            box = KeyCap(hotkeys.OPTIONS, current[action])
            box.changed.connect(lambda key, action=action: self._hotkey_picked(action, key))
            self.hotkey_boxes[action] = box
            self._row(column, hotkeys.LABELS[action], subs[action], box)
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

    def _refresh_clone(self) -> None:
        clone = self._clone
        show = clone.supported() and clone.ready() and not clone.in_clone()
        self.clone_button.setVisible(show)

    def _clone_undo(self) -> None:
        if ask_box.ask(
            self.window(),
            "还原桌面分身",
            "要把桌面分身的设置改回去吗？分身里的游戏和工具会被关掉。",
            "还原",
            icon_name="rotate-ccw",
        ):
            self._clone.run_setup(undo=True)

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
            shell = getattr(self.window(), "_bd2_shell", None)
            if shell is None:
                self._offer_relaunch()
                return
            # This page is thrown away by it: not from its own menu's press.
            QTimer.singleShot(0, shell, shell.change_language)

    def let_go(self) -> None:
        from src.ui.shell import hotkeys

        hotkeys.off_changed(self._show_hotkeys)
        self.about.hand_over()

    def _offer_relaunch(self) -> None:
        """The language did not change by itself: a tool opened again has it."""
        if data.busy():
            self.language_row.set_sub("正在跑，跑完后重新打开工具就会换成新语言")
            return
        if ask_box.ask(
            self.window(), "换语言", "要现在重新打开工具吗？", "现在重开", "等一下",
            icon_name="languages",
        ):
            from src.ui.shell.relaunch import relaunch

            app = getattr(data.og(), "app", None)
            if app is None or not relaunch(app):
                self.language_row.set_sub("没办法自动重开，请自己关掉工具再打开")

    def _set_waits(self) -> None:
        from src.ui.shell import wait_settings_dialog

        if wait_settings_dialog.ask(self.window()):
            self.wait_button.setText(self._waits_text())

    @staticmethod
    def _waits_text() -> str:
        return tf(
            "{start} / {login} 秒",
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
        self.clone_smooth_toggle.set_checked_quietly(clone_smooth.enabled())
        self.status_bar_toggle.set_checked_quietly(game_status_bar.enabled())
        self.move_switch.set_value(move_mode())
        self.version_button.setText(t(version_button_text()))
        self.wait_button.setText(self._waits_text())
        self.game_size.refresh()
        self.wechat_toggle.set_checked_quietly(self._wechat_on())
        self._show_wechat()
        login = data.task_by_class_name("AutoLoginTask")
        if self.login_toggle is not None and login is not None:
            self.login_toggle.set_checked_quietly(bool(getattr(login, "enabled", False)))
        if self.home_button is not None:
            self.home_button.setEnabled(actions.can_start())
        self._show_hotkeys()
        self._refresh_clone()
