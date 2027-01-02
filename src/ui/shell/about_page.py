"""设置's upper half: the tool's name and version, its update, and the words
that used to be the 关于 page (merged into 设置, Leo 2026-12-22).

:class:`AboutHero` is the banner: logo, version, 更新内容 / 致谢, and the update
controls.  Those are ok's own ``UpdateCard``, moved here
from its old page so the launcher's update check, badge and restart keep
working; it only exists in installs made by the PyAppify launcher, not in a
source checkout.  :class:`NotesDialog` and :class:`CreditsDialog` open over
the tool; :class:`LinksCard` keeps GitHub, B站 and 爱发电 together with their
logos; :class:`LegalCard` holds Leo's 防骗 note (2026-12-08: a copy from
anywhere but GitHub is a scam) and the 使用须知.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import shiboken6
from ok import Logger
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QSizePolicy, QWidget
from qfluentwidgets import ScrollArea

from src.ui import text_fit
from src.ui.shell import icons, motion, theme, update_notes
from src.ui.shell.floating import Floating
from src.ui.shell.hero import FLAT, ChipButton, Hero
from src.ui.shell.progress_button import ProgressButton
from src.ui.shell.run_chips import StateChip
from src.ui.shell.widgets import (
    Button,
    Card,
    Heading,
    HeadTile,
    IconLabel,
    LeadIcon,
    MiniButton,
    Picture,
    Text,
    attach_hint,
    hbox,
    mix,
    set_prop,
    t,
    vbox,
)

logger = Logger.get_logger(__name__)

ICON_FILE = Path(__file__).resolve().parents[3] / "icons" / "icon.png"
LOGO_SIDE = 70

# The public repository (YES-BD2, Leo 2026-10-08); empty hides GitHub.
PROJECT_URL = "https://github.com/nobell001/YES-BD2"

# Leo's B站 home page (2026-12-08 「放我的B站首頁 用一個B站ICON小圖示就好」);
# empty hides the icon.
BILIBILI_URL = "https://space.bilibili.com/141516781"

# Leo's 爱发电 page (2027-01-02 「設定裡面 多一個我的愛發店網址」), the same link
# as the README's last section; empty hides it.
AFDIAN_URL = "https://afdian.com/a/Hooooooocha"

# Leo's own words (2026-12-08), written in 繁中; the zh_TW catalog shows them
# exactly as he typed them, the other languages translate them.  Leo asked
# for it 「在稍微顯眼處」: an amber box right under the version cards.
SCAM_NOTICE = (
    "如果你是从Github以外之来源获得此程序(软件)，包含但不限于任何攻略网和电商平台"
    "(如X鱼，X多)，都是被骗，且您的电脑有可能会有中毒风险，请尽速删除本程序(软件)"
    "并从Github下载，此软件开源并永久免费"
)

NOTICE = (
    "这个工具免费、开源，不收任何费用。",
    "不是游戏官方的工具，跟游戏公司没有关系。",
    "自动操作有帐号风险，请了解后自己决定要不要用。",
)

SOUSEHA = "https://browndust2-db.souseha.com/"
# souseha's page for each UI language (checked 2026-10-05).
SOUSEHA_PATHS = {"zh_TW": "tw", "zh_HK": "tw", "zh": "cn", "en": "en", "ja": "ja", "ko": "ko"}


@dataclass(frozen=True)
class Credit:
    name: str
    who: str
    what: str
    url: str


# Everything the tool is built on or learned from (code, docs/dev-notes and
# THIRD_PARTY_NOTICES.md checked 2026-10-05).  Names stay as their authors
# write them; ``what`` follows the UI language.
CREDITS = (
    Credit("ok-bd2", "GodRaymond233", "这个工具的起点", "https://github.com/GodRaymond233/ok-bd2"),
    Credit(
        "ok-script", "ok-oldking", "底层框架和一键更新", "https://github.com/ok-oldking/ok-script"
    ),
    Credit(
        "PyQt-Fluent-Widgets",
        "zhiyiYo",
        "界面元件",
        "https://github.com/zhiyiYo/PyQt-Fluent-Widgets",
    ),
    Credit(
        "BetterGI", "babalae", "桌面分身的做法", "https://github.com/babalae/better-genshin-impact"
    ),
    Credit(
        "ChildStream", "mattxslv", "桌面分身的画面窗口", "https://github.com/mattxslv/childstream"
    ),
    Credit("MaaBD2", "JZPPP", "跑图路线的想法", "https://github.com/JZPPP/MaaBD2"),
    Credit("BD2DB 图鉴", "souseha", "游戏名称、角色和装备资料", SOUSEHA),
    Credit(
        "跑商售卖物品表",
        "時樂淵 · bilibili",
        "跑商要卖哪些东西",
        "https://space.bilibili.com/14949646",
    ),
    Credit("OnnxOCR / PP-OCRv5", "ok-oldking", "文字辨识", "https://github.com/ok-oldking/OnnxOCR"),
    Credit("OpenCC", "BYVoid", "简繁转换", "https://github.com/BYVoid/OpenCC"),
    Credit(
        "Chiron GoRound TC",
        "Chiron Fonts",
        "界面字体（SIL OFL 1.1）",
        "https://github.com/chiron-fonts/chiron-go-round-tc",
    ),
    Credit(
        "思源黑体 Noto Sans",
        "Google",
        "界面字体（SIL OFL 1.1）",
        "https://fonts.google.com/noto/specimen/Noto+Sans+TC",
    ),
)


def _locale() -> str:
    try:
        from ok import og

        from src.ui.traditional import _locale_name

        return _locale_name(getattr(og, "app", None))
    except Exception:
        return ""


def souseha_url(locale_name: str | None = None) -> str:
    name = _locale() if locale_name is None else locale_name
    for prefix in (name, name.split("_")[0]):
        if prefix in SOUSEHA_PATHS:
            return f"{SOUSEHA}{SOUSEHA_PATHS[prefix]}/"
    return SOUSEHA


def open_url(url: str) -> None:
    if url == SOUSEHA:
        url = souseha_url()
    QDesktopServices.openUrl(QUrl(url))


class VersionNumber(QWidget):
    """The version in big thin violet digits, on one baseline with ``beside``."""

    SIZE = 32

    def __init__(self, text: str, beside: Text, parent=None):
        super().__init__(parent)
        self._text = text
        self._beside = beside
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def text(self) -> str:
        return self._text

    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(self.SIZE)
        return theme.thin(font)

    def sizeHint(self) -> QSize:
        width = QFontMetrics(self._font()).horizontalAdvance(self._text)
        return QSize(width + 4, self._beside.sizeHint().height())

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setFont(self._font())
        painter.setPen(theme.color("tag_ink"))
        base = self.height() - self._beside.fontMetrics().descent()
        painter.drawText(QPointF(0, base), self._text)


class AboutHero(Hero):
    """The banner of 设置; see the module's text."""

    def __init__(self, window, sidebar=None, parent=None):
        super().__init__("YES-BD2", "settings", FLAT, parent)
        from ok import og

        self._window = window
        self._sidebar = sidebar
        self._notes = update_notes.load()
        self._startup = self._startup_change()
        self.update_card = None
        config = getattr(og, "config", None) or {}

        logo = Picture(str(ICON_FILE) if ICON_FILE.exists() else None, radius=20)
        logo.setFixedSize(LOGO_SIDE, LOGO_SIDE)
        self.top.layout().insertWidget(0, logo, 0, Qt.AlignVCenter)
        # The version stands thin beside the name.
        self.words.removeWidget(self.title)
        name = hbox(None, (0, 0, 0, 0), 14)
        name.addWidget(self.title, 0, Qt.AlignBottom)
        self.title.setWordWrap(False)
        self.version_text = VersionNumber(
            str(config.get("version") or "").removeprefix("v"), self.title
        )
        self.version_text.setVisible(bool(self.version_text.text()))
        name.addWidget(self.version_text, 0, Qt.AlignBottom)
        name.addStretch(1)
        self.words.insertLayout(1, name)

        self.notes_chip = self.add_chip(ChipButton("更新内容", "file-text", self.show_notes))
        self.credits_chip = self.add_chip(ChipButton("致谢", "heart", self.show_credits))
        self.update_chip = self.add_chip(StateChip("", "download"))
        self.update_chip.hide()

        state = hbox(None, (0, 0, 0, 0), 6)
        self.status_icon = IconLabel("circle-check", 16, "ok", 2.2)
        self.status_icon.hide()
        state.addWidget(self.status_icon, 0, Qt.AlignVCenter)
        self.status_text = Text("", "ok", elide=True)
        self.status_text.hide()
        state.addWidget(self.status_text, 1, Qt.AlignVCenter)
        self.error_text = Text("", "bad", wrap=True)
        self.error_text.hide()
        self.words.insertLayout(3, state)
        self.words.insertWidget(4, self.error_text)
        self.words.setSpacing(7)

        # Shrinks into a spinner while checking, then a check (Leo 2026-11-24).
        self.check_button = ProgressButton(
            "检查更新", "primary", "refresh-cw", on_click=self.check_for_updates
        )
        self.check_button.setProperty("tall", "lg")
        self.check_button.setMinimumWidth(200)
        self.check_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._checking = False
        self._available = False
        self.side.addWidget(self.check_button)
        self._take_update_card()
        self._shown_notes = self._default_notes()
        self._go_on()

    def _take_update_card(self) -> None:
        """ok's version list and test-version box move out of its card into
        the banner; its buttons stay in the card, kept as a hidden holder."""
        card = getattr(getattr(self._window, "about_tab", None), "update_card", None)
        if card is None:
            self.check_button.hide()
            return
        self.update_card = card
        card.setParent(self)
        card.hide()
        strip = QWidget()
        self.version_strip = strip
        row = hbox(strip, (0, 0, 0, 0), 8)
        for name in ("version_combo", "test_version_checkbox"):
            widget = getattr(card, name, None)
            if isinstance(widget, QWidget):
                widget.setParent(strip)
                row.addWidget(widget, 0, Qt.AlignVCenter)
        combo = getattr(card, "version_combo", None)
        if isinstance(combo, QWidget):
            attach_hint(combo, t("切换版本"))
        checkbox = getattr(card, "test_version_checkbox", None)
        if isinstance(checkbox, QWidget):
            checkbox.setText(t("包含测试版"))
        # ok's own buttons stay in the hidden card; these violet twins press
        # them and copy their text, so update and download work as before.
        self.download_button = Button(
            "", "secondary", "download", on_click=self._press("download_button")
        )
        self.apply_button = Button("", "primary", "download", on_click=self._press("update_button"))
        row.addStretch(1)
        self.side.addWidget(self.download_button)
        self.side.addWidget(self.apply_button)
        self.side.addWidget(strip)
        self._following: list[tuple] = []  # (signal, method) pairs of the card
        self._hook_update_card(card)
        for signal, follow in (
            ("check_started", self._check_started),
            ("update_available_changed", self._update_available),
        ):
            try:
                getattr(card, signal).connect(follow)
                self._following.append((getattr(card, signal), follow))
            except Exception as exc:
                logger.warning(f"about: no {signal} signal ({exc})")
        if hasattr(card, "_set_notes"):
            notes_edit = getattr(card, "notes_edit", None)
            if notes_edit is not None:
                notes_edit.hide()
                notes_edit.setMaximumHeight(0)
            card._set_notes = self._picked_version_notes
        self._sync_controls()

    def _go_on(self) -> None:
        """Show what another language's 设置 left in the card (hand_over): a
        check going on, its result, the version picked."""
        card = self.update_card
        left = card.__dict__.pop("_bd2_left", None) if card is not None else None
        if left is None:
            return
        if left["checking"]:
            self._check_started()
        self._update_available(left["available"])
        label = getattr(card, "status_label", None)
        if label is not None:
            self._show_status(label.text(), left["error"])
        if getattr(card, "versions", None) and not getattr(card, "_busy", False):
            card._selection_changed()
        self._sync_controls()

    def hand_over(self) -> None:
        """This page is thrown away (another language): ok's card goes back
        to the window as it was, for the page that comes next."""
        card, self.update_card = self.update_card, None
        if card is None:
            return
        for name in (*self._hooked, "_set_notes"):
            card.__dict__.pop(name, None)
        for signal, follow in self._following:
            try:
                signal.disconnect(follow)
            except (RuntimeError, TypeError) as exc:
                logger.warning(f"about: a signal of the update card was not let go ({exc})")
        card._bd2_left = {
            "checking": self._checking,
            "available": self._available,
            "error": not self.error_text.isHidden(),
        }
        card.setParent(self._window)
        card.hide()
        for name in ("version_combo", "test_version_checkbox"):
            widget = getattr(card, name, None)
            if isinstance(widget, QWidget):
                widget.setParent(card)

    def _hook_update_card(self, card) -> None:
        """Mirror the card's state in the new controls after each of its steps."""
        self._hooked: list[str] = []

        def after(name, follow):
            original = getattr(card, name, None)
            if not callable(original):
                return

            def wrapped(*args, **kwargs):
                result = original(*args, **kwargs)
                follow(*args, **kwargs)
                return result

            setattr(card, name, wrapped)
            self._hooked.append(name)

        after("_set_status", self._show_status)
        after("_set_busy", lambda *_a, **_k: self._sync_controls())
        after("_set_version_controls_visible", lambda *_a, **_k: self._sync_controls())
        after("_selection_changed", lambda *_a, **_k: self._sync_controls())
        combo = getattr(card, "version_combo", None)
        if isinstance(combo, QWidget) and hasattr(combo, "currentIndexChanged"):
            combo.currentIndexChanged.connect(self._version_picked)
            self._following.append((combo.currentIndexChanged, self._version_picked))

    def _version_picked(self, *_args) -> None:
        self._sync_controls()

    def _show_status(self, message="", error=False, *_args) -> None:
        """「已是最新版本」 in green under the chips; errors in rose."""
        card = self.update_card
        tr = getattr(card, "tr", lambda text: text)
        message = str(message or "")
        if self._checking and message != tr("Checking for updates…"):
            # The first word after 「正在检查」 is the result: a check when the
            # list came back (newest or not), plain button again on an error.
            self._checking = False
            self.check_button.finish(not error)
        if error:
            self.status_text.hide()
            self.status_icon.hide()
            self.error_text.set_text(message)
            self.error_text.setVisible(bool(message))
            self._sync_controls()
            return
        self.error_text.hide()
        if message == tr("Click to check for updates"):
            message = ""
        latest = message == tr("No updates available.")
        set_prop(self.status_text, "role", "ok" if latest else "sub")
        self.status_text.set_text(message)
        self.status_text.setVisible(bool(message))
        icon, colour = ("circle-check", "ok") if latest else ("loader-circle", "ink3")
        self.status_icon.set_icon(icon, colour)
        self.status_icon.setVisible(bool(message))
        self._sync_controls()

    def _press(self, name: str):
        def press():
            button = getattr(self.update_card, name, None)
            if button is not None and button.isEnabled():
                button.click()

        return press

    def _sync_controls(self) -> None:
        card = self.update_card
        if card is None:
            return
        busy = bool(getattr(card, "_busy", False))
        # While its own check runs the button spins (and ignores clicks)
        # instead of turning grey.
        self.check_button.setEnabled(not busy or self.check_button.working())
        # 更新 shows only when another version is picked, 下载 only when the
        # check failed; either takes the place of 检查更新.
        other = False
        for mine, name, shown in (
            (self.apply_button, "update_button", lambda b: b.isEnabled()),
            (self.download_button, "download_button", lambda b: not b.isHidden()),
        ):
            button = getattr(card, name, None)
            visible = isinstance(button, QWidget) and shown(button)
            if visible and mine.text() != button.text():
                mine.setText(button.text())
            mine.setVisible(visible)
            other = other or (visible and mine is self.apply_button)
        self.check_button.setVisible(not other or self.check_button.working())

    def _update_available(self, available: bool) -> None:
        self._available = bool(available)
        self.update_chip.show_state("有新版本" if available else "")
        if available:
            self.update_chip.set_icon("download")
        self.update_chip.set_lit(available)
        if self._sidebar is not None and "settings" in getattr(self._sidebar, "items", {}):
            self._sidebar.items["settings"].set_badge("有新版本" if available else "")

    def _check_started(self) -> None:
        self._checking = True
        self.check_button.start()

    def check_for_updates(self) -> None:
        if self.check_button.working():
            return
        if self.update_card is not None:
            self.update_card.check_for_updates()

    # ---------------------------------------------------------- 更新内容

    @staticmethod
    def _startup_change():
        try:
            from ok.ui.qt.util.pyappify_startup import get_startup_version_change

            return get_startup_version_change()
        except Exception:
            return None

    def notes(self) -> tuple[str, list[str]]:
        """(which versions, their note lines): what the last update brought,
        else this version's own, or the version picked in the list."""
        return self._shown_notes

    def show_notes(self) -> None:
        NotesDialog(*self.notes(), self.window()).exec()

    def show_credits(self) -> None:
        CreditsDialog(self.window()).exec()

    def _set_shown_notes(self, title: str, lines: list[str], picked: bool = False) -> None:
        self._shown_notes = (title, lines)
        # Another version picked in the list: 更新内容 is that one's now.
        self.notes_chip.set_lit(picked)
        self.notes_chip.set_hint(title if picked else "")

    def _current_version(self) -> str:
        from ok import og

        config = getattr(og, "config", None) or {}
        card_version = getattr(self.update_card, "current_version", "") if self.update_card else ""
        return str(card_version or config.get("version") or "")

    def _default_notes(self) -> tuple[str, list[str]]:
        change = self._startup
        if change and getattr(change, "from_version", None):
            old, new = change.from_version, change.to_version
            lines = update_notes.notes_between(self._notes, old, new)
            if lines is None:
                lines = update_notes.split_lines(getattr(change, "content", "") or "")
            return f"{old} → {new}", lines
        current = self._current_version()
        lines = update_notes.notes_between(self._notes, None, current) or []
        if not lines and change:
            lines = update_notes.split_lines(getattr(change, "content", "") or "")
        return current, lines

    def _picked_version_notes(self, text: str) -> None:
        """Stands in for the update controls' notes: they land in 更新内容."""
        combo = getattr(self.update_card, "version_combo", None)
        target = combo.currentText() if combo is not None else ""
        current = self._current_version()
        same = update_notes.version_key(target) == update_notes.version_key(current)
        if not text or not target or same:
            self._set_shown_notes(*self._default_notes())
            return
        lines = update_notes.notes_between(self._notes, current, target)
        if lines is None:
            lines = update_notes.split_lines(text)
        self._set_shown_notes(f"{current} → {target}", lines, picked=True)


class _InfoDialog(Floating):
    """A window that only tells something: a title, its content, ×."""

    SPACING = 12

    def __init__(self, icon_name: str, title: str, parent: QWidget | None):
        super().__init__(parent)
        head = hbox(None, (0, 0, 0, 0), 12)
        head.addWidget(HeadTile(icon_name))
        self.title = Text(title, "h2")
        head.addWidget(self.title)
        self.sub = Text("", "sub")
        head.addWidget(self.sub, 1)
        self.close_button = MiniButton("x", "关闭", self.accept, 30, "ink2")
        head.addWidget(self.close_button)
        self.column.addLayout(head)


class NotesDialog(_InfoDialog):
    """更新内容: a dot before every line, in a list that scrolls (Leo
    2026-10-10 「更新內容 要可以滾動 然後每行前面要有 小圓點 不要重複」)."""

    PANEL_WIDTH = 560
    MAX_LIST_HEIGHT = 480

    def __init__(self, version: str, lines: list[str], parent: QWidget | None = None):
        super().__init__("file-text", "更新内容", parent)
        self.sub.set_text(version)
        self.scroll = ScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(ScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.scroll.viewport().setStyleSheet("background: transparent;")
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        self.lines = vbox(holder, (0, 0, 10, 0), 8)
        self.scroll.setWidget(holder)
        self.column.addWidget(self.scroll)
        self.heads: list[Text] = []
        self.rows: list[Text] = []
        self.pictures: list[QWidget] = []
        for line in lines or ["这个版本没有留下更新内容"]:
            row = hbox(None, (0, 0, 0, 0), 9)
            row.addWidget(Text("•", "accent"), 0, Qt.AlignTop)
            title, change = update_notes.title_and_change(line)
            told = vbox(None, (0, 0, 0, 0), 2)
            if title:
                self.heads.append(Text(title, "card_title", wrap=True))
                told.addWidget(self.heads[-1])
            text = Text(change, "sub" if title else "", wrap=True)
            told.addWidget(text)
            self._add_picture(told, line)
            row.addLayout(told, 1)
            self.lines.addLayout(row)
            self.rows.append(text)
        self.lines.addStretch(1)
        self._fit()

    def _add_picture(self, column, line: str) -> None:
        """The game screenshot of a note that has one; a click shows it large."""
        from src.ui.shell.guide_page import GuidePicture, picture_path
        from src.ui.traditional import is_traditional

        name = update_notes.picture_for(line, is_traditional(_locale()))
        if name is None or not Path(picture_path(name)).is_file():
            return
        picture = GuidePicture(name, self.PANEL_WIDTH)
        self.pictures.append(picture)
        column.addSpacing(6)
        column.addWidget(picture)

    def _fit(self) -> None:
        """As tall as the lines, up to MAX_LIST_HEIGHT; past that it scrolls."""
        width = self.scroll.viewport().width() or self.PANEL_WIDTH - 2 * self.PAD[0]
        wanted = self.lines.heightForWidth(width) if self.lines.hasHeightForWidth() else -1
        if wanted < 0:
            wanted = self.lines.sizeHint().height()
        height = max(1, min(wanted, self.MAX_LIST_HEIGHT))
        if self.scroll.height() != height:
            self.scroll.setFixedHeight(height)

    def _place(self) -> None:
        super()._place()
        # Queued before the window closed: its list is gone (live 2K 2026-12-22).
        if hasattr(self, "scroll") and shiboken6.isValid(self.scroll):
            self._fit()


class CreditTile(QAbstractButton):
    """One project we thank: its name, who made it, what it gave us."""

    HEIGHT = 58

    def __init__(self, credit: Credit, parent=None):
        super().__init__(parent)
        self.url = credit.url
        self._who = credit.who
        self._name = t(credit.name)
        self._what = t(credit.what)
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(200)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self._hover = motion.HoverFade(self, self.update)
        attach_hint(self, credit.url)
        self.clicked.connect(lambda *_: open_url(self.url))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        hover = float(self._hover.value)
        painter.setPen(Qt.NoPen)
        painter.setBrush(mix(theme.color("well"), theme.color("accent_soft"), hover))
        corner = float(theme.shape("inset"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)
        font = theme.body_font(self.font())
        font.setPixelSize(theme.size("text_md"))
        painter.setFont(font)
        metrics = painter.fontMetrics()
        room = self.width() - 28
        name = metrics.elidedText(self._name, Qt.ElideRight, room)
        top = QRectF(14, 7, room, 22)
        painter.setPen(mix(theme.color("ink"), theme.color("tag_ink"), hover))
        text_fit.draw(painter, top, Qt.AlignVCenter | Qt.AlignLeft, name)
        used = metrics.horizontalAdvance(name) + 8
        painter.setPen(theme.color("ink3"))
        if room - used > 30:
            who = metrics.elidedText(self._who, Qt.ElideRight, room - used)
            text_fit.draw(painter, top.adjusted(used, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, who)
        font.setPixelSize(theme.size("text_sm"))
        painter.setFont(font)
        what = painter.fontMetrics().elidedText(self._what, Qt.ElideRight, room)
        painter.setPen(theme.color("ink2"))
        text_fit.draw(painter, QRectF(14, 29, room, 20), Qt.AlignVCenter | Qt.AlignLeft, what)


class CreditsDialog(_InfoDialog):
    """致谢: every project the tool uses or learned from, two to a row."""

    PANEL_WIDTH = 640

    def __init__(self, parent: QWidget | None = None):
        super().__init__("heart", "致谢", parent)
        self.sub.set_text("参考或使用了这些项目")
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        self.tiles: list[CreditTile] = []
        for index, credit in enumerate(CREDITS):
            tile = CreditTile(credit)
            self.tiles.append(tile)
            grid.addWidget(tile, index // 2, index % 2)
        self.column.addLayout(grid)


class LinkTile(QAbstractButton):
    """One of Leo's pages: its violet logo and its name, side by side in the
    middle like the other buttons of 设置 (Leo 2027-01-02 「看起來不協調」:
    a violet square under the heading's own, small words, all at the left)."""

    HEIGHT = 48
    LOGO = 22
    GAP = 10
    TEXT = 16

    def __init__(self, icon_name: str, name: str, url: str, hint: str = "", parent=None):
        super().__init__(parent)
        self.url = url
        self._icon = icon_name
        self.setText(t(name))
        self.setFixedHeight(self.HEIGHT)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self._hover = motion.HoverFade(self, self.update)
        attach_hint(self, t(hint) if hint else "")
        self.clicked.connect(lambda *_: open_url(self.url))

    def _font(self) -> QFont:
        font = theme.body_font(self.font())
        font.setPixelSize(text_fit.text_px(self.TEXT))
        return font

    def _words(self) -> int:
        return QFontMetrics(self._font()).horizontalAdvance(self.text())

    def sizeHint(self) -> QSize:
        return QSize(self.LOGO + self.GAP + self._words() + 32, self.HEIGHT)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        hover = float(self._hover.value)
        painter.setPen(Qt.NoPen)
        painter.setBrush(mix(theme.color("well"), theme.color("accent_soft"), hover))
        corner = float(theme.shape("inset"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)
        words = self._words()
        left = (self.width() - self.LOGO - self.GAP - words) / 2
        logo = QRectF(left, (self.height() - self.LOGO) / 2, self.LOGO, self.LOGO)
        icons.paint(painter, logo, self._icon, theme.color("tag_ink"))
        painter.setFont(self._font())
        painter.setPen(mix(theme.color("ink"), theme.color("tag_ink"), hover))
        # The letters' own middle on the logo's (Leo 2027-01-02
        # 「圖示和字沒有水平對齊」).
        base = self.height() / 2 - text_fit.ink_middle(painter.font(), self.text())
        painter.drawText(QPointF(logo.right() + self.GAP, base), self.text())


class LinksCard(Card):
    """GitHub, B站 and 爱发电 in a block of their own (Leo 2027-01-02
    「都不要放上面」「用個額外區塊 有icon 放一起」)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        column = vbox(self, (22, 12, 22, 14), 10)
        column.addWidget(Heading("link-2", "相关链接"))
        row = hbox(None, (0, 0, 0, 0), 10)
        self.tiles: dict[str, LinkTile] = {}
        for icon_name, name, url, hint in (
            ("github", "GitHub", PROJECT_URL, "源代码、下载、回报问题"),
            ("bilibili", "B站首页", BILIBILI_URL, ""),
            ("afdian", "爱发电", AFDIAN_URL, ""),
        ):
            if url:
                self.tiles[icon_name] = LinkTile(icon_name, name, url, hint)
                row.addWidget(self.tiles[icon_name], 1)
        column.addLayout(row)
        self.setVisible(bool(self.tiles))


class LegalCard(Card):
    """Leo's 防骗 note with the amber alert icon, then the 使用须知."""

    def __init__(self, parent=None):
        super().__init__(parent)
        column = vbox(self, (20, 12, 20, 12), 8)
        self.scam_text = Text(SCAM_NOTICE, "sub", wrap=True)
        self.notice_text = Text(" ".join(t(line) for line in NOTICE), "sub", wrap=True)
        for icon, colour, text in (
            ("circle-alert", "warn", self.scam_text),
            ("shield", "tag_ink", self.notice_text),
        ):
            row = hbox(None, (0, 0, 0, 0), 10)
            row.addWidget(LeadIcon(icon, 16, colour, text))
            row.addWidget(text, 1)
            column.addLayout(row)
