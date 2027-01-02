"""使用说明: a short picture guide for new players (Leo, 2026-10-05).

Bullets, not paragraphs (Leo: 「條列式言簡意賅…提示即可」), one topic at a time
(2026-10-22 「要分類 卡片型式」「不要下拉」), chosen beside the title: 微信通知
first, then the two ways to run the dailies with a nudge to look at the
settings once, the two game settings 跑图 depends on, and 桌面分身
(:mod:`clone_guide_page`).  The game pictures are Leo's own screenshots with
the parts to look at circled (assets/ui/guide); a click shows one large.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QSizePolicy, QWidget

from src.compat.safe_json import write_text_atomic
from src.ui.shell import theme
from src.ui.shell.page import Page, pill
from src.ui.shell.widgets import (
    Button,
    Card,
    Heading,
    LeadIcon,
    Picture,
    Segmented,
    Separator,
    Text,
    fade_in,
    hbox,
    vbox,
)

ROOT = Path(__file__).resolve().parents[3]
GUIDE_DIR = ROOT / "assets" / "ui" / "guide"
# Remembers that the guide was opened once, so the sidebar stops pointing at it.
SEEN_FILE = ROOT / "configs" / "ui_guide.json"
WECHAT_NOTE = "免费版每天 5 则，一天跑一次只用 1 则。只发完成几项、失败原因和用时，不发账号名称。"


def picture_path(name: str) -> str:
    """A picture of the guide folder; a PNG unless ``name`` says otherwise."""
    return str(GUIDE_DIR / (name if Path(name).suffix else f"{name}.png"))


def seen(key: str = "seen") -> bool:
    """Whether the guide (or another first-visit note, by ``key``) was shown once."""
    try:
        return bool(json.loads(SEEN_FILE.read_text(encoding="utf-8")).get(key))
    except (OSError, ValueError, AttributeError):
        return False


def mark_seen(key: str = "seen") -> None:
    try:
        try:
            marks = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            marks = {}
        if not isinstance(marks, dict):
            marks = {}
        marks[key] = True
        SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        write_text_atomic(SEEN_FILE, json.dumps(marks))
    except OSError:
        pass


class GuidePicture(Picture):
    """A guide screenshot: keeps its shape, at most ``max_width`` wide; click to enlarge."""

    def __init__(self, name: str, max_width: int, parent=None):
        super().__init__(picture_path(name), parent, radius=theme.corner(4, 10))
        self._max_width = max_width
        native = self._pixmap.size()
        self._ratio = native.height() / native.width() if native.width() else 0.6
        self.setMaximumWidth(max_width)
        policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self._enlarge)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return round(min(width, self._max_width) * self._ratio)

    def sizeHint(self) -> QSize:
        return QSize(self._max_width, self.heightForWidth(self._max_width))

    def minimumSizeHint(self) -> QSize:
        return QSize(120, round(120 * self._ratio))

    def _enlarge(self) -> None:
        from src.ui.shell.live_view import PictureDialog

        PictureDialog(self._path, self).exec()

    def set_path(self, path: str | None) -> None:
        self._path = path or ""
        super().set_path(path)


class StepNumber(QWidget):
    """The thin violet number in front of a step."""

    def __init__(self, number: int, parent=None):
        super().__init__(parent)
        self._number = str(number)
        self.setFixedSize(26, 30)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.TextAntialiasing)
        font = QFont(self.font())
        font.setPixelSize(27)
        painter.setFont(theme.thin(font))
        painter.setPen(theme.color("tag_ink"))
        painter.drawText(QRectF(self.rect()), Qt.AlignLeft | Qt.AlignVCenter, self._number)


def steps(column, lines, gap: int = 14) -> None:
    """Numbered steps, one under the other."""
    for number, line in enumerate(lines, 1):
        row = hbox(None, (0, 0, 0, 0), 14)
        row.addWidget(StepNumber(number), 0, Qt.AlignTop)
        row.addWidget(Text(line, "guide", wrap=True), 1, Qt.AlignVCenter)
        column.addLayout(row)
        if number < len(lines):
            column.addSpacing(gap)


def halves(panel: QWidget) -> tuple:
    """Two columns side by side."""
    row = hbox(None, (0, 0, 0, 0), 40)
    left, right = vbox(None, (0, 0, 0, 0), 0), vbox(None, (0, 0, 0, 0), 0)
    row.addLayout(left, 1)
    row.addLayout(right, 1)
    panel.layout().addLayout(row)
    return left, right


class GuidePage(Page):
    """One card, its topic chosen beside the title; ← and → turn it too."""

    interval = 60000
    TOPICS = (
        ("wechat", "微信通知"),
        ("start", "开始跑日常"),
        ("map", "跑图设置"),
        ("clone", "桌面分身"),
    )

    def __init__(self, navigate: Callable[[str], None] | None = None, sidebar=None):
        super().__init__("shellGuide", "使用说明")
        self._navigate = navigate
        self.tabs = Segmented(
            [key for key, _label in self.TOPICS], "wechat", labels=dict(self.TOPICS)
        )
        self.tabs.changed.connect(self.show_topic)
        self.put_beside_title(self.tabs)

        self.card = Card()
        inside = vbox(self.card, (24, 18, 24, 22), 0)
        self.panels: dict[str, QWidget] = {}
        for key, build in (
            ("wechat", self._build_wechat),
            ("start", self._build_start),
            ("map", self._build_map),
            ("clone", self._build_clone),
        ):
            panel = build()
            panel.hide()
            inside.addWidget(panel)
            self.panels[key] = panel
        self.body.addWidget(self.card)
        self.body.addStretch(1)

        for key, step in ((Qt.Key_Left, -1), (Qt.Key_Right, 1)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda s=step: self.go(s))
        self.show_topic("wechat")
        # Leo 2026-10-09: always marked 必看 (it used to go once opened);
        # 2026-10-22 in a soft rose.
        if sidebar is not None and "guide" in getattr(sidebar, "items", {}):
            sidebar.items["guide"].set_badge("必看", "must")

    def showEvent(self, event):
        super().showEvent(event)
        if not seen():
            mark_seen()

    def refresh(self) -> None:
        if self.topic() == "clone":
            self.panels["clone"].refresh()

    # ---------------------------------------------------------- turning

    def topic(self) -> str:
        return self.tabs.value()

    def show_topic(self, topic: str) -> None:
        self.tabs.set_value(topic)
        for key, panel in self.panels.items():
            panel.setVisible(key == topic)
        fade_in(self.panels[topic])
        if self.isVisible():
            self.refresh()

    def go(self, step: int) -> None:
        keys = [key for key, _label in self.TOPICS]
        at = keys.index(self.topic()) + step
        if 0 <= at < len(keys):
            self.show_topic(keys[at])

    # ---------------------------------------------------------- pieces

    @staticmethod
    def _panel() -> QWidget:
        panel = QWidget()
        vbox(panel, (0, 0, 0, 0), 0)
        return panel

    def _go(self, key: str) -> None:
        if self._navigate is not None:
            self._navigate(key)

    # ---------------------------------------------------------- 1 微信通知

    def _build_wechat(self) -> QWidget:
        """跑完通知 (src/utils/run_notify.py): where to get a Server酱 SendKey
        and where it goes; the setup window in 设置 has the same steps."""
        panel = self._panel()
        column = panel.layout()
        column.addWidget(Heading("send", "微信通知（跑完通知）"))
        column.addSpacing(6)
        column.addWidget(Text("一键完成日常跑完，结果自动发到你自己的微信", "guide_note", wrap=True))
        column.addSpacing(18)
        steps(
            column,
            (
                "打开 Server酱 网站：sct.ftqq.com/sendkey",
                "用微信扫码登录，照网页提示关注公众号",
                "复制 SCT 开头的那一串 SendKey",
                "回到工具：左边「设置」→「跑完发到微信」，点「开始设置」",
                "粘贴 SendKey，按「发测试」",
                "微信收到测试后按「完成」，以后每次跑完都会发",
            ),
        )
        buttons = hbox(None, (40, 20, 0, 12), 10)
        buttons.addWidget(
            Button("打开 Server酱 网站", "secondary", "external-link", on_click=self._site)
        )
        buttons.addWidget(
            Button("去设置", "secondary", "settings", on_click=lambda: self._go("settings"))
        )
        buttons.addStretch(1)
        column.addLayout(buttons)
        note = hbox(None, (40, 0, 0, 0), 8)
        words = Text(WECHAT_NOTE, "sub", wrap=True)
        note.addWidget(LeadIcon("info", 16, "tag_ink", words))
        note.addWidget(words, 1)
        column.addLayout(note)
        return panel

    @staticmethod
    def _site() -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from src.utils import run_notify

        QDesktopServices.openUrl(QUrl(run_notify.SITE))

    # ---------------------------------------------------------- 2 开始跑

    def _build_start(self) -> QWidget:
        panel = self._panel()
        panel.layout().addWidget(Text("两种跑法，在「今天」选好再按「开始」", "guide_note", wrap=True))
        panel.layout().addSpacing(16)
        for column, icon, title, tag, lines in zip(
            halves(panel),
            ("mouse", "monitor"),
            ("这台桌面", "桌面分身"),
            ("最常用", "边跑边用电脑"),
            (
                (
                    "游戏开在前面，工具直接点游戏",
                    "跑的时候不要动鼠标、键盘",
                    "游戏没开会先问你，再帮你开",
                ),
                (
                    "游戏在另一个分身窗口里跑，缩小也照跑",
                    "电脑照常用，鼠标键盘不会被抢",
                    "要 Windows 专业版；怎么设置看上面的「桌面分身」",
                ),
            ),
        ):
            head = Heading(icon, title)
            head.add(pill(tag))
            column.addWidget(head)
            column.addSpacing(14)
            steps(column, lines)
            column.addStretch(1)

        panel.layout().addSpacing(20)
        panel.layout().addWidget(Separator())
        panel.layout().addSpacing(16)
        call = hbox(None, (0, 0, 0, 0), 10)
        call.addWidget(Heading("sliders-horizontal", "先看一次设置"))
        call.addWidget(
            Text("要跑哪些、跑几次、要不要做料理，都在这几页", "guide_note", wrap=True), 1
        )
        for key, label in (("home", "今天"), ("trade", "跑商"), ("map", "跑图")):
            call.addWidget(Button(label, "secondary", on_click=lambda k=key: self._go(k)))
        panel.layout().addLayout(call)
        return panel

    # ---------------------------------------------------------- 3 跑图

    def _build_map(self) -> QWidget:
        """The two 跑图 settings.  (The minimap card went, Leo 2026-12-07:
        the tool shrinks an enlarged minimap itself.)"""
        panel = self._panel()
        # Leo 2026-12-24 (YES-BD2 #177: 跑图 on cartridges the player had never
        # opened): his own words, first on the page.
        need = hbox(None, (0, 0, 0, 0), 8)
        words = Text(
            "用这个功能前，建议先通关，并手动开启所有传送阵，否则很容易出错", "guide", wrap=True
        )
        need.addWidget(LeadIcon("info", 18, "tag_ink", words))
        need.addWidget(words, 1)
        panel.layout().addLayout(need)
        panel.layout().addSpacing(12)
        panel.layout().addWidget(Text("跑图前，游戏里先设好这两样", "guide_note", wrap=True))
        panel.layout().addSpacing(16)
        left, right = halves(panel)
        left.addWidget(Heading("zap", "四个技能放同一组"))
        left.addSpacing(12)
        left.addWidget(GuidePicture("skills", 268), 0, Qt.AlignLeft)
        left.addSpacing(16)
        steps(
            left,
            (
                # Leo 2026-12-05 「只要技能欄這四個技能有在同一個tab裡面就好 不用照
                # 順序排」「壓制要是最先的」.
                "右下角技能：探查、吸收、召集、压制四个放在同一组（哪一格都可以）",
                "用哪一组技能（TAB 切换的 1/2/3）都可以",
                "战斗区域先按压制清怪，再按探查、吸收、召集",
                "跑商要做料理：料理技能也要放在右下角（哪一组、哪一格都可以）",
                "建议跑之前先放好",
            ),
            8,
        )
        left.addStretch(1)
        head = Heading("users-round", "战场角色设置")
        head.add(pill("重要", "must"))
        right.addWidget(head)
        right.addSpacing(12)
        right.addWidget(GuidePicture("battle_dialog", 500), 0, Qt.AlignLeft)
        right.addSpacing(16)
        steps(right, ("点画面最下面中间的按钮",))
        right.addSpacing(6)
        button = hbox(None, (40, 0, 0, 0), 0)
        button.addWidget(GuidePicture("battle_button", 240))
        button.addStretch(1)
        right.addLayout(button)
        right.addSpacing(8)
        for number, line in (
            (2, "「天赋技能使用角色设置」一定要选右边的「战场角色」"),
            (3, "上面的阵形选哪个都可以"),
        ):
            row = hbox(None, (0, 0, 0, 0), 14)
            row.addWidget(StepNumber(number), 0, Qt.AlignTop)
            row.addWidget(Text(line, "guide", wrap=True), 1, Qt.AlignVCenter)
            right.addLayout(row)
            right.addSpacing(8)
        right.addStretch(1)
        return panel

    # ---------------------------------------------------------- 4 桌面分身

    @staticmethod
    def _build_clone() -> QWidget:
        from src.ui.shell.clone_guide_page import CloneGuide

        return CloneGuide()
