"""A picture shown over the whole window."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QDialog

from src.ui.shell import cover, motion, theme
from src.ui.shell.widgets import draw_fitted


class PictureDialog(QDialog):
    """A picture filling most of the window; any click closes it."""

    def __init__(self, path: str, parent=None, pixmap: QPixmap | None = None):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self._pixmap = pixmap if pixmap is not None else QPixmap(path)
        # Opens with a short fade, the picture rising a little into place.
        self._open = motion.Tween(self, self.update, 200, 0.0)
        if parent is not None:
            window = parent.window()
            cover.follow(self, window)
        cover.delete_when_closed(self)

    def showEvent(self, event):
        super().showEvent(event)
        self._open.go(1.0)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        shown = float(self._open.value)
        painter.fillRect(self.rect(), theme.color("shot", 0.86 * shown))
        if self._pixmap.isNull():
            return
        painter.setOpacity(shown)
        area = QRectF(self.rect().adjusted(40, 40, -40, -40)).translated(0, 12 * (1 - shown))
        draw_fitted(painter, area, self._pixmap, self.devicePixelRatioF())

    def mouseReleaseEvent(self, event):
        self.accept()

    def keyPressEvent(self, event):
        self.accept()
