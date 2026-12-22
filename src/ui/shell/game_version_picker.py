"""选游戏版本: a card with 原版 on the left and 独立客户端 on the right (Leo 2026-12-03).

「我希望不要藏在設定裡 彈一張卡片出來 讓用戶二選一 左邊是原客戶端 右邊是解放版本」,
「程式可以自動抓到遊戲位置，右方解放版本的卡片裡也有一個(點我下載安裝檔)」,
「也要讓用戶可以選擇遊戲位置」.

Shown once when the tool opens and no version was picked yet, and from 设置 →
游戏 → 游戏版本.  Each side shows where that copy was found (the Starter's
list, then the usual Neowiz folder), with 选择游戏位置 to point at another
folder.  确定 saves the side picked (configs/game_version.json) and the tool
opens that copy from then on; 以后再说 leaves everything as it was.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QUrl, QVariantAnimation
from PySide6.QtGui import QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import QFileDialog, QFrame, QGraphicsOpacityEffect, QWidget

from src import game_path
from src.ui.shell import icons, motion, theme
from src.ui.shell.floating import Floating, Panel
from src.ui.shell.widgets import Button, IconTile, Text, attach_hint, hbox, mix, set_prop, vbox

# As short as it can be (Leo 12-03 「卡片可以盡量精簡」): a title, then per side
# its name, the folder (or why there is none) and two small buttons.
TITLE = "选择游戏版本"
SIDES = {
    "10000001": ("原版", "gamepad-2"),
    "10000002": ("独立客户端", "thumbs-up"),
}
NOT_FOUND = "没找到，请选位置"
PICK_FOLDER = "选位置"
DOWNLOAD = "下载安装档"
NO_GAME_HERE = "这里没有 BrownDust II.exe"
PICK_MS = 240
BADGE_MS = 320
PRESS_MS = 220
PRESS_DIP = 0.015  # a press shrinks the tile to 98.5 %
BADGE_SIZE = 24
ENTER_MS = 360
ENTER_STAGGER_MS = 90
OK = "确定"
LATER = "以后再说"
PANEL_WIDTH = 680


class VersionCard(QFrame):
    """One side; the whole tile picks it.

    The panel is already a white card, so the two sides are not cards on it
    (Leo 12-03 「淡紫的卡片底色和卡片顏色過於相近」): they sit in the sunken
    ``well`` fill like a Segmented choice, and the picked one rises to the
    ``raised`` fill with a violet edge.
    """

    def __init__(self, choice: game_path.VersionChoice, on_pick: Callable[[str], None], parent=None):
        super().__init__(parent)
        self.game_id = choice.game_id
        self.path = choice.path
        self.source = choice.source
        self._on_pick = on_pick
        self._picked = False
        # Motion (Leo 12-03 「也要漂亮的動效」): the pick eases the fill and edge
        # over, the ✓ badge pops in with a small overshoot, hover tints the
        # edge, a press dips the tile a little.
        self._pick = motion.Tween(self, self.update, PICK_MS, 0.0)
        self._badge = motion.Tween(self, self.update, BADGE_MS, 0.0, QEasingCurve.OutBack)
        self._press = motion.Tween(self, self.update, PRESS_MS, 0.0, QEasingCurve.OutBack)
        self._hover = motion.HoverFade(self, self.update)
        self.setCursor(Qt.PointingHandCursor)
        name, icon_name = SIDES.get(choice.game_id, (choice.label, "gamepad-2"))

        column = vbox(self, (18, 16, 18, 16), 10)
        # In the middle of the card; the ✓ badge is painted in the right corner.
        column.addWidget(IconTile(icon_name, 32), 0, Qt.AlignHCenter)
        title = Text(name, "card_title")
        title.setAlignment(Qt.AlignCenter)
        column.addWidget(title)

        # One line: the folder, or why there is none.  A path wraps badly
        # (「C:」 alone on a line): cut it, whole one on hover.
        self.path_text = Text("", "muted", elide=True)
        self.path_text.elide_mode = Qt.ElideMiddle  # the 1000000x end tells the two apart
        self.path_text.setAlignment(Qt.AlignCenter)
        self.path_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        column.addWidget(self.path_text)

        buttons = hbox(None, (0, 0, 0, 0), 8)
        buttons.addStretch(1)
        self.pick_button = Button(PICK_FOLDER, "secondary", "folder-open", on_click=self._browse)
        buttons.addWidget(self.pick_button)
        self.download_button = None
        if choice.game_id == game_path.GAME_VERSION_IDS[1]:
            self.download_button = Button(DOWNLOAD, "ghost", "download", on_click=open_download_page)
            buttons.addWidget(self.download_button)
        buttons.addStretch(1)
        column.addLayout(buttons)
        self._show_path()
        self.set_picked(False)

    def _show_path(self, problem: str = "") -> None:
        note = problem or ("" if self.path else NOT_FOUND)
        self.path_text.set_text(note or self.path)
        attach_hint(self.path_text, self.path)
        set_prop(self.path_text, "tone", "bad" if note else "")

    def set_picked(self, picked: bool) -> None:
        self._picked = picked
        self._pick.go(1.0 if picked else 0.0)
        self._badge.go(1.0 if picked else 0.0)
        self.update()

    @property
    def mark_shown(self) -> bool:
        return self._picked

    def hide_for_entrance(self) -> None:
        self._fade = QGraphicsOpacityEffect(self)
        self._fade.setOpacity(0.0)
        self.setGraphicsEffect(self._fade)

    def enter(self) -> None:
        """Fade in once the panel has opened; the effect goes away after it
        (an opacity effect re-renders every child off screen)."""
        fade = self.graphicsEffect()
        if not isinstance(fade, QGraphicsOpacityEffect):
            return
        anim = QVariantAnimation(self)
        anim.setDuration(ENTER_MS)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(lambda value: fade.setOpacity(float(value)))
        anim.finished.connect(lambda: self.setGraphicsEffect(None))
        anim.start(QVariantAnimation.DeleteWhenStopped)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        picked = float(self._pick.value)
        hover = float(self._hover.value) * (1.0 - picked)
        dip = 1.0 - PRESS_DIP * float(self._press.value)
        corner = float(theme.radius())
        # A clear edge on both looks (Leo 12-03 「深色也不好看 框太不明顯」):
        # 1.5 px well2 line on the other side, 2.5 px accent on the picked one.
        width = 1.5 + 1.0 * picked
        edge = mix(mix(theme.color("well2"), theme.color("accent"), 0.55 * hover), theme.color("accent"), picked)
        fill = mix(mix(theme.color("well"), theme.color("accent_soft"), 0.45 * hover), theme.color("accent_soft"), picked)
        whole = QRectF(self.rect())
        painter.translate(whole.center())
        painter.scale(dip, dip)
        painter.translate(-whole.center())
        inset = width / 2
        painter.setPen(QPen(edge, width))
        painter.setBrush(fill)
        painter.drawRoundedRect(whole.adjusted(inset, inset, -inset, -inset), corner, corner)
        pop = float(self._badge.value)
        if pop > 0.01:
            side = BADGE_SIZE * pop
            centre = QPointF(whole.right() - 22 - BADGE_SIZE / 2, whole.top() + 20 + BADGE_SIZE / 2)
            disc = QRectF(centre.x() - side / 2, centre.y() - side / 2, side, side)
            painter.setPen(Qt.NoPen)
            painter.setBrush(theme.color("accent"))
            painter.drawEllipse(disc)
            pad = side * 0.24
            icons.paint(painter, disc.adjusted(pad, pad, -pad, -pad), "check", theme.color("card"), 2.6)

    def mouseReleaseEvent(self, event):
        self._press.go(0.0)
        super().mouseReleaseEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press.go(1.0)
            self._on_pick(self.game_id)
        super().mousePressEvent(event)

    def _browse(self) -> None:
        start = self.path or "C:\\Neowiz\\Browndust2"
        folder = QFileDialog.getExistingDirectory(self.window(), PICK_FOLDER, start)
        if folder:
            self.use_folder(folder)
        self._on_pick(self.game_id)

    def use_folder(self, folder: str) -> bool:
        """Take a folder the player pointed at; False (and a note) when no game is there."""
        found = game_path.game_folder(folder)
        if not found:
            self._show_path(NO_GAME_HERE)
            return False
        self.path, self.source = found, "picked"
        self._show_path()
        return True


def open_download_page() -> None:
    """The bundled Starter installer; the official site when it is missing or
    Windows would not open it."""
    installer = game_path.LIBERATED_INSTALLER
    if installer.is_file() and QDesktopServices.openUrl(QUrl.fromLocalFile(str(installer))):
        return
    QDesktopServices.openUrl(QUrl(game_path.LIBERATED_DOWNLOAD_URL))


class GameVersionPicker(Floating):
    PANEL_WIDTH = PANEL_WIDTH - 2 * Panel.SHADOW

    def __init__(self, parent: QWidget | None = None, choices: list[game_path.VersionChoice] | None = None):
        super().__init__(parent)
        choices = game_path.version_choices() if choices is None else choices
        column = self.column
        column.addWidget(Text(TITLE, "h1"))

        row = hbox(None, (0, 4, 0, 4), 14)
        self.cards = [VersionCard(choice, self.pick) for choice in choices]
        for card in self.cards:
            row.addWidget(card, 1)
        column.addLayout(row)

        buttons = hbox(None, (0, 4, 0, 0), 8)
        buttons.addStretch(1)
        self.later_button = Button(LATER, "secondary", on_click=self.reject)
        buttons.addWidget(self.later_button)
        self.ok_button = Button(OK, "primary", on_click=self.save)
        buttons.addWidget(self.ok_button)
        column.addLayout(buttons)

        chosen = game_path.chosen_game_id()
        start = next((card for card in self.cards if card.game_id == chosen and card.path), None)
        if start is None:
            start = next((card for card in self.cards if card.path), None)
        self.picked = ""
        self.pick(start.game_id if start else "")
        for card in self.cards:
            card.hide_for_entrance()

    def showEvent(self, event):
        super().showEvent(event)
        # The two sides fade in one after the other as the panel rises.
        for index, card in enumerate(self.cards):
            QTimer.singleShot(ENTER_STAGGER_MS * (index + 1), card.enter)

    def pick(self, game_id: str) -> None:
        self.picked = game_id
        for card in self.cards:
            card.set_picked(card.game_id == game_id)
        card = self.card(game_id)
        self.ok_button.setEnabled(bool(card and card.path))

    def card(self, game_id: str) -> VersionCard | None:
        return next((card for card in self.cards if card.game_id == game_id), None)

    def save(self) -> None:
        card = self.card(self.picked)
        if card is None or not card.path:
            return
        for each in self.cards:
            if each.source == "picked" and each.path:
                game_path.set_game_path(each.game_id, each.path)
        game_path.set_chosen_game_id(card.game_id)
        self.accept()


def ask(window: QWidget | None, on_done: Callable[[bool], None] | None = None) -> GameVersionPicker | None:
    """Open the card (not blocking); ``on_done(saved)`` when it closes."""
    if window is None:
        return None
    picker = GameVersionPicker(window)
    if on_done is not None:
        picker.finished.connect(lambda result: on_done(bool(result)))
    picker.open()
    return picker


def needs_asking() -> bool:
    """Never picked yet."""
    try:
        return not game_path.chosen_game_id()
    except Exception:
        return False
