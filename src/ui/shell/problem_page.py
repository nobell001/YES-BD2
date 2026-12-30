"""回报问题: copy or save a run's 问题摘要 to send the author (Leo 2026-10-09).

Two places, both easy to find (Leo: 「那個地方也要方便找」): beside the
results on 今天 whenever a run did not fully finish, and this page in the
sidebar, where any run of the last days can be picked, a fine one too
(「没失败但觉得不对劲」).  Each offers 复制图片 (the main one), 保存图片 (to
the desktop), 复制文字 (four short lines) and 回报到 GitHub (a zip the player
saves where they pick, then the folder and a filled-in new-issue page open;
Leo 2026-12-15).
"""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QSizePolicy, QWidget

from src.tasks import problem_report
from src.ui.shell import data, motion, problem_image, theme
from src.ui.shell.page import PAGE_GAP, ListScroll, Page
from src.ui.shell.progress_button import ProgressButton
from src.ui.shell.widgets import (
    SHADOW_MARGINS,
    Alert,
    Button,
    Card,
    IconLabel,
    Separator,
    StateIcon,
    Text,
    attach_hint,
    clear_layout,
    empty_state,
    fade_in,
    fmt_clock,
    hbox,
    repolish,
    set_prop,
    t,
    tf,
    vbox,
)

FEEDBACK_MS = 2500
GITHUB_BADGE = "推荐"
GITHUB_WHY = "日志、当掉记录和截图一次打包，作者最快找到原因"
GITHUB_BUTTON = "一键回报到 GitHub"
OTHER_WAYS = "其他方式：贴到留言区或聊天框"
PAGE_SUB = "选一次运行，推荐按「一键回报到 GitHub」，存好文件后浏览器会打开回报页，把文件拖进去就好。没失败但觉得不对劲也可以。"


def run_line(record: dict) -> str:
    """'手动停止 · 停在「每周跑图」' under a run's title."""
    ended = t(problem_image.ended_text(record))
    problem = record.get("problem") or {}
    if problem.get("task"):
        return tf("{ended} · 停在「{task}」", ended=ended, task=t(problem["task"]))
    return ended


def state_of(record: dict) -> str:
    ended = record.get("ended")
    if ended == problem_report.DONE:
        return "done"
    if ended in (problem_report.STOPPED, problem_report.SETUP):
        return "skip"
    return "fail"


class Preview(QWidget):
    """The top of the picture at the card's width; a click shows all of it."""

    clicked = Signal()

    def __init__(self, height: int, whole: bool = False, parent=None):
        """``height`` always, or with ``whole`` at most: then a short picture
        ends where it ends."""
        super().__init__(parent)
        self._image = QImage()
        self._scaled: QImage | None = None
        self._room = height
        self._whole = whole
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

    def set_image(self, image: QImage) -> None:
        self._image = image
        self._scaled = None
        self._fit()
        self.update()

    def set_room(self, height: int) -> None:
        if height != self._room:
            self._room = height
            self._fit()

    def _fit(self) -> None:
        if self._whole and not self._image.isNull():
            tall = round(self._image.height() * self.width() / self._image.width())
            self.setFixedHeight(max(1, min(self._room, tall)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self._fit()

    def _fitted(self, width: float) -> QImage:
        """The picture shrunk smoothly to ``width`` once (painting it scaled
        down three times over left the small text ragged)."""
        ratio = self.devicePixelRatioF()
        side = max(1, round(width * ratio))
        if self._scaled is None or self._scaled.width() != side:
            self._scaled = self._image.scaledToWidth(side, Qt.SmoothTransformation)
            self._scaled.setDevicePixelRatio(ratio)
        return self._scaled

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        painter.fillPath(path, theme.color("inset"))
        if not self._image.isNull():
            painter.save()
            painter.setClipPath(path)
            painter.drawImage(rect.topLeft(), self._fitted(rect.width()))
            painter.restore()
        painter.setPen(QPen(theme.color("line2"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class ReportActions(QWidget):
    """Preview, 复制图片, 保存图片, 复制文字 and a line saying what happened.

    Each button first uploads the run's full record anonymously (once per
    record) so the picture and text carry its 上传代号 (Leo 2026-11-05
    「可以複製圖片 圖片裡面有代號 讓我能填就好」); when the upload fails,
    the button still does its job, without a code.
    """

    # (record path, code, why not): the upload ran beside the window.
    uploaded = Signal(str, str, str)

    def __init__(self, preview_height: int, wide: bool = False, parent=None):
        """``wide``: the 回报问题 page has the room to put each choice's words
        beside its buttons, the picture last."""
        super().__init__(parent)
        self._record: dict | None = None
        self._image: QImage | None = None
        # What to do once the upload of the shown record is back.
        self._pending = None
        self._uploading = False
        layout = vbox(self, (0, 0, 0, 0), 10)
        self.preview = Preview(preview_height, whole=wide)
        self.preview.clicked.connect(self._show_picture)
        if not wide:
            layout.addWidget(self.preview)
        # Leo 2026-12-15 「應該要以一鍵回報到GITHUB為主(加上推薦)」: the main
        # button packs everything into a zip and a window walks the player
        # through saving it and dragging it into the filled-in issue page.
        self.report_github = ProgressButton(
            GITHUB_BUTTON, "primary", "send", "lg", on_click=self._report_github
        )
        head = hbox(None, (0, 0, 0, 0), 14 if wide else 8)
        if wide:
            self.report_github.setProperty("tall", "xl")
            head.addWidget(self.report_github)
        head.addWidget(Text(GITHUB_BADGE, "pill"), 0, Qt.AlignVCenter)
        head.addWidget(Text(GITHUB_WHY, "sub" if wide else "muted", wrap=True), 1)
        layout.addLayout(head)
        if not wide:
            layout.addWidget(self.report_github)
        self.github_saved = GithubSaved()
        layout.addWidget(self.github_saved)
        # The other three turn into a spinner while they work (the upload
        # can take a while), then show a check (Leo 2026-11-24).
        self.copy_image = ProgressButton(
            "复制图片", "secondary", "image", on_click=self._copy_image
        )
        self.save_image = ProgressButton(
            "保存图片", "secondary", "download", on_click=self._save_image
        )
        self.copy_text = ProgressButton(
            "复制文字", "secondary", "file-text", on_click=self._copy_text
        )
        row = hbox(None, (0, 0, 0, 0), 8)
        if wide:
            layout.addSpacing(4)
            layout.addWidget(Separator())
            layout.addSpacing(2)
            row.addWidget(Text(OTHER_WAYS, "sub", wrap=True), 1)
        else:
            layout.addWidget(Text(OTHER_WAYS, "muted"))
        for button in (self.copy_image, self.save_image, self.copy_text):
            row.addWidget(button, 0 if wide else 1)
        layout.addLayout(row)
        self.uploaded.connect(self._upload_done)
        self.note = Text("", "muted", wrap=True)
        self.note.setAlignment(Qt.AlignRight if wide else Qt.AlignHCenter)
        layout.addWidget(self.note)
        if wide:
            layout.addWidget(self.preview)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._reset_note)
        self._reset_note()

    def set_record(self, record: dict | None) -> None:
        same = (record or {}).get("path") == (self._record or {}).get("path")
        self._record = record
        if not same:
            self._image = None
            self._pending = None
            for button in self._buttons():
                button.reset()
            self.github_saved.clear()
            self.preview.set_image(self.image() if record else QImage())
            self._reset_note()
        self._enable()

    def _buttons(self) -> tuple:
        return (self.copy_image, self.save_image, self.copy_text, self.report_github)

    def _enable(self) -> None:
        for button in self._buttons():
            button.setEnabled(self._record is not None and not self._uploading)

    def image(self) -> QImage:
        if self._image is None and self._record is not None:
            self._image = problem_image.render(self._record)
        return self._image or QImage()

    def _reset_note(self) -> None:
        self.copy_image.set_label("复制图片")
        self.copy_image.set_icon_name("image")
        from src.utils import report_upload

        if report_upload.enabled():
            self.note.set_text("会先匿名上传这次的完整记录，图片里有代号。不含账号和电脑用户名")
        else:
            self.note.set_text("复制后到留言区或聊天框按 Ctrl+V 粘贴。不含账号和电脑用户名")

    def _done(self, text: str, ms: int = FEEDBACK_MS) -> None:
        self.note.set_text(text)
        self._timer.start(ms)

    # ------------------------------------------------------------ upload

    def _with_code(self, action) -> bool:
        """Upload the record once, then ``action(why)`` ("" = it has a code).

        False when ``action`` will not run (no record, another upload busy).
        """
        if self._record is None:
            return False
        from src.utils import report_upload

        if not report_upload.enabled():
            action("")  # no upload station yet: the button just does its job
            return True
        if self._record.get("upload_code") or self._uploading:
            if not self._uploading:
                action("")
                return True
            return False

        record = dict(self._record)
        shot = report_upload.jpeg(self.image())
        self._uploading = True
        self._pending = action
        self._enable()
        self._timer.stop()
        self.note.set_text("正在上传这次的完整记录…")

        def run():
            try:
                code, why = report_upload.upload(record, picture=lambda _record: shot)
            except Exception:
                code, why = "", report_upload.NO_NETWORK
            self.uploaded.emit(str(record.get("path") or ""), code, why)

        threading.Thread(target=run, name="ReportUpload", daemon=True).start()
        return True

    def _upload_done(self, path: str, code: str, why: str) -> None:
        self._uploading = False
        action, self._pending = self._pending, None
        self._enable()
        if self._record is None or str(self._record.get("path") or "") != path:
            for button in (self.copy_image, self.save_image, self.copy_text):
                button.finish(False)
            return  # another record is shown now
        if code:
            self._record["upload_code"] = code
            self._image = None
            self.preview.set_image(self.image())  # the picture now shows the code
        if action is not None:
            action("" if code else why)

    def _said(self, done: str, why: str) -> str:
        """What the note says after a button: with why the upload failed, if it did."""
        return tf("{done}（没有代号：{why}）", done=t(done), why=t(why)) if why else done

    # ------------------------------------------------------------ buttons

    def _press(self, button: ProgressButton, act) -> None:
        """Spin ``button`` until ``act(why)`` has run; it returns False on failure."""
        if button.working():
            return
        button.start()

        def run(why: str) -> None:
            ok = act(why)
            button.finish(ok is not False)

        if not self._with_code(run):
            button.reset()

    def _copy_image(self) -> None:
        def act(why: str) -> None:
            from PySide6.QtGui import QGuiApplication

            QGuiApplication.clipboard().setImage(self.image())
            self.copy_image.set_label("图片已复制")
            self.copy_image.set_icon_name("check")
            self._done(self._said("图片已复制，到留言区或聊天框按 Ctrl+V 粘贴", why))

        self._press(self.copy_image, act)

    def _copy_text(self) -> None:
        def act(why: str) -> None:
            problem_image.copy_text(self._record)
            self._done(self._said("文字已复制，到留言区或聊天框按 Ctrl+V 粘贴", why))

        self._press(self.copy_text, act)

    def _save_image(self) -> None:
        def act(why: str) -> None:
            folder = problem_image.desktop()
            path = folder / problem_image.file_name(self._record)
            try:
                saved = self.image().save(str(path), "PNG")
            except Exception:
                saved = False
            if saved:
                self._done(self._said(tf("已保存到桌面：{name}", name=path.name), why))
            else:
                self._done("没能保存到桌面")
            return saved

        self._press(self.save_image, act)

    def _report_github(self) -> None:
        if self._record is None:
            return
        self.github_saved.run(self, self._record, self.image())

    def _show_picture(self) -> None:
        if self._record is None:
            return
        from PySide6.QtGui import QPixmap

        from src.ui.shell.live_view import PictureDialog

        PictureDialog("", self, pixmap=QPixmap.fromImage(self.image())).exec()


def ask_zip_path(parent: QWidget, start: Path) -> str:
    """Where the player wants the zip (Leo 2026-12-15 「要讓用戶選地方，
    不然反而會不知道下載在哪」); "" when they cancelled."""
    from PySide6.QtWidgets import QFileDialog

    path, _ = QFileDialog.getSaveFileName(
        parent.window() if parent is not None else None, t("回报文件存到哪里"), str(start), "Zip (*.zip)"
    )
    return path or ""


SAVED_TEXT = "已保存到：{path}"
SAVED_NEXT = "浏览器已打开 GitHub 回报页，把这个文件拖进页面，再按 Create 就好。没有 GitHub 账号，就把文件发给作者。"
SAVED_NO_BROWSER = "没能打开浏览器：请自己打开 YES-BD2 的 GitHub 回报页，或把文件发给作者。"


def export_to_github(parent: QWidget, record: dict | None, image=None) -> tuple[Path | None, str]:
    """一键回报到 GitHub (Leo 2026-12-15 「按下去…選擇桌面，然後同時瀏覽器也會打開
    會報ISSUE的地方」): the save window (the player picks where), the zip,
    then the folder with it selected and the filled-in issue page open by
    themselves.  (where it was saved, "") or (None, what went wrong; "" =
    cancelled).  ``record`` None packs the logs alone (YES-BD2 #128)."""
    from src.utils import report_github

    picked = ask_zip_path(parent, problem_image.desktop() / report_github.zip_name(record))
    if not picked:
        return None, ""
    path = Path(picked)
    if path.suffix.lower() != ".zip":
        path = path.with_name(path.name + ".zip")
    shot = report_github.png_of(image) if image is not None else None
    picture = (lambda _record: shot) if shot else None
    if not report_github.save(record, path, picture=picture):
        return None, tf("没能保存到 {path}，换个位置再试一次", path=str(path))
    report_github.show_in_folder(path)
    return path, ""


GUIDE_BEFORE_TITLE = "一键回报到 GitHub"
# Few words (Leo 2026-12-15 「也不用那麼多說明字吧」): the page's own first
# line already says to drag the file in.
GUIDE_BEFORE = "按下回报后保存 ZIP 文件，存好后会自动打开浏览器至 issue，上传 ZIP 文件即可"
GUIDE_GO = "去回报"
SMALL_CORNER = theme.size("corner_report")


def small_corner(widget: QWidget) -> QWidget:
    """The 回报 card's small corner on a button or box."""
    widget.setProperty("corner", "small")
    return widget


class GithubGuide(QDialog):
    """The plain card over the tool at the press (Leo 2026-12-15 「按下後要有
    指引」「左邊這樣就好了吧」「知道了改成去回報」): one line on what happens, and
    去回报 opens the save window; once saved the page and folder open and the
    card goes away.  Small corners (「你一定要用這種圓角風格的嗎」)."""

    WIDTH = 520

    def __init__(self, parent: QWidget | None, on_go=None):
        super().__init__(parent)
        from src.ui.shell import cover

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setStyleSheet(theme.style_sheet())
        self.card = Card(self, corner=SMALL_CORNER)
        column = vbox(self.card, (22, 18, 22, 18), 10)
        head = hbox(None, (0, 0, 0, 0), 8)
        head.addWidget(IconLabel("send", 20, "accent"), 0, Qt.AlignVCenter)
        self.title = Text(GUIDE_BEFORE_TITLE, "h2")
        head.addWidget(self.title, 1)
        # Leo 2026-12-15 「右上角要有叉」: close = no report.
        self.close_button = small_corner(Button("", "ghost", "x", on_click=self.reject))
        self.close_button.setFixedSize(28, 28)
        head.addWidget(self.close_button, 0, Qt.AlignTop)
        column.addLayout(head)
        self.drag = Text(GUIDE_BEFORE, "sub", wrap=True)
        column.addWidget(self.drag)
        self.error = Text("", "bad", wrap=True)
        self.error.hide()
        column.addWidget(self.error)
        row = hbox(None, (0, 6, 0, 0), 8)
        row.addStretch(1)
        self.go_button = small_corner(Button(GUIDE_GO, "primary", "send", on_click=on_go))
        row.addWidget(self.go_button)
        column.addLayout(row)
        self.card.setFixedWidth(self.WIDTH)
        if parent is not None:
            cover.follow(self, parent.window(), self._place)
        cover.delete_when_closed(self)
        self._place()

    def failed(self, why: str) -> None:
        self.error.set_text(why)
        self.error.show()
        self._place()

    def _place(self) -> None:
        self.card.adjustSize()
        x = max(0, (self.width() - self.card.width()) // 2)
        y = max(0, (self.height() - self.card.height()) // 2)
        self.card.move(x, y)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def paintEvent(self, _event):
        QPainter(self).fillRect(self.rect(), theme.color("shot", 0.45))

    def mouseReleaseEvent(self, event):
        if not self.card.geometry().contains(event.position().toPoint()):
            self.accept()
        super().mouseReleaseEvent(event)


BANNER_FAILED = "这次有项目没跑完，回报给作者能更快修好"
BANNER_ITEM = "「{name}」没跑完，回报给作者能更快修好"


class ReportBanner(Card):
    """The 回报 entry right on the 结算 page, under the numbers, when a run did
    not fully finish (Leo 2026-12-15 「跑完日常或中斷時應該就要有個精緻的匯出鍵」
    「不夠明顯」「視覺上很醜 很割裂」): the same Card as the four number boxes
    above it, with the page's main button.  A clean run shows only the small
    button at the top."""

    def __init__(self, on_click=None, parent=None):
        super().__init__(parent)
        row = hbox(self, (20, 14, 18, 14), 12)
        row.addWidget(IconLabel("send", 24, "accent"), 0, Qt.AlignVCenter)
        texts = vbox(None, (0, 0, 0, 0), 2)
        head = hbox(None, (0, 0, 0, 0), 8)
        self.title = Text(BANNER_FAILED, "h3")
        head.addWidget(self.title)
        head.addWidget(Text(GITHUB_BADGE, "pill"), 0, Qt.AlignVCenter)
        head.addStretch(1)
        texts.addLayout(head)
        texts.addWidget(Text(GITHUB_WHY, "muted", wrap=True))
        row.addLayout(texts, 1)
        self.button = Button(GITHUB_BUTTON, "primary", "send", "lg", on_click=on_click)
        row.addWidget(self.button, 0, Qt.AlignVCenter)

    def set_item(self, name: str | None) -> None:
        self.title.set_text(tf(BANNER_ITEM, name=name) if name else BANNER_FAILED)


class GithubSaved(Alert):
    """The small card after 一键回报到 GitHub: where the file is, drag it into
    the page that just opened (Leo 2026-12-15 「只要告訴用戶存好檔後，瀏覽器會
    自動打開，然後把檔案放上去就好」).  The tool's own Alert box."""

    def __init__(self, parent=None):
        super().__init__("ok", parent)
        self._path: Path | None = None
        self._record: dict | None = None
        self.guide = True
        self.last_guide: GithubGuide | None = None
        layout = vbox(self, (14, 10, 14, 10), 6)
        self.where = Text("", "sub", wrap=True)
        self.next = Text("", "sub", wrap=True)
        layout.addWidget(self.where)
        layout.addWidget(self.next)
        row = hbox(None, (0, 2, 0, 0), 8)
        self.folder_button = Button("打开文件夹", "secondary", "folder-open", "sm", on_click=self._folder)
        self.page_button = Button("再打开回报页", "secondary", "external-link", "sm", on_click=self._page)
        row.addWidget(self.folder_button)
        row.addWidget(self.page_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.hide()

    def run(self, parent: QWidget, record: dict | None, image=None) -> None:
        """Press → the guide card; 去回报 → save window → folder + browser,
        the card closes and the small card on the page says where the file is."""
        if not self.guide:
            self._export(parent, None, record, image)
            return
        guide = GithubGuide(parent)
        guide.go_button.clicked.connect(lambda: self._export(guide, guide, record, image))
        self.last_guide = guide
        guide.open()

    def _export(self, parent, guide: GithubGuide | None, record: dict | None, image=None) -> None:
        path, why = export_to_github(parent, record, image)
        if path is None:
            if guide is not None and why:
                guide.failed(why)  # cancelled: the card stays, 去回报 again
            if why:
                self.setProperty("alert", "bad")
                repolish(self)
                self.where.set_text(why)
                self.next.hide()
                self.folder_button.hide()
                self.page_button.hide()
                self.show()
            return
        self._path, self._record = path, record
        self.setProperty("alert", "ok")
        repolish(self)
        self.where.set_text(tf(SAVED_TEXT, path=str(path)))
        self.next.show()
        self.folder_button.show()
        self.page_button.show()
        opened = self._page()
        self.next.set_text(SAVED_NEXT if opened else SAVED_NO_BROWSER)
        self.show()
        if guide is not None:
            guide.accept()

    def clear(self) -> None:
        self._path = None
        self.hide()

    def _folder(self) -> None:
        from src.utils import report_github

        if self._path is not None:
            report_github.show_in_folder(self._path)

    def _page(self) -> bool:
        from src.utils import report_github

        if self._path is None:
            return False
        return report_github.open_issue_page(report_github.issue_url(self._record, self._path.name))


class LogsReportCard(Card):
    """Under the list: the logs alone, for a crash no run was saved for
    (YES-BD2 #128 「回报问题这里也没投闪退相关的」)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = vbox(self, (16, 12, 16, 12), 10)
        row = hbox(None, (0, 0, 0, 0), 12)
        row.addWidget(
            Text("列表里没有那一次（例如工具突然关掉）？也可以只把日志回报到 GitHub", "sub", wrap=True), 1
        )
        self.button = Button("只回报日志", "secondary", "send", on_click=self._report)
        row.addWidget(self.button, 0, Qt.AlignVCenter)
        layout.addLayout(row)
        self.saved = GithubSaved()
        layout.addWidget(self.saved)

    def _report(self) -> None:
        self.saved.run(self, None)


def why_text(record: dict) -> str:
    """'找不到第 12 章卡带 · 手动停止': why the run stopped where it did."""
    problem = record.get("problem") or {}
    parts = [t(str(problem.get("stage") or "")), t(str(problem.get("note") or ""))]
    if parts[1] and parts[1] in parts[0]:
        parts.pop()
    how = problem_image.HOW_TEXT.get(problem.get("how"), "") if problem else ""
    return " · ".join(part for part in parts if part) or t(how)


class RunRow(QWidget):
    """One run in the 回报问题 list: when, what, how it ended (more of that
    behind the mouse); the chosen one stands on a soft ground."""

    chosen = Signal(str)
    HEIGHT = 44

    def __init__(self, record: dict, parent=None):
        super().__init__(parent)
        self.path = record.get("path") or ""
        self._on = motion.Tween(self, self.update, 160, 0.0)
        self._selected = False
        self._hover = motion.HoverFade(self, self.update)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.HEIGHT)
        layout = hbox(self, (12, 0, 14, 0), 14)
        layout.addWidget(Text(data.clock_text(record.get("finished")), "clock"))
        layout.addWidget(Text(record.get("label") or "", "h3", elide=True), 1)
        layout.addWidget(StateIcon(state_of(record), 16), 0, Qt.AlignVCenter)
        attach_hint(self, run_line(record))

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self._on.go(1.0 if on else 0.0)

    def paintEvent(self, _event):
        shown = max(float(self._on.value), 0.5 * float(self._hover.value))
        if shown <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setOpacity(shown)
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("well"))
        corner = float(theme.shape("button"))
        painter.drawRoundedRect(QRectF(self.rect()), corner, corner)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.chosen.emit(self.path)
        super().mouseReleaseEvent(event)


class ProblemPage(Page):
    interval = 4000
    LEAST_PICTURE = 150

    def __init__(self):
        super().__init__("shellProblem", "回报问题", PAGE_SUB)
        self.sub.setWordWrap(False)
        self._records: list[dict] = []
        self._shown_key = None
        self._chosen = ""
        # Nothing looked at since the page was opened (filled in the background,
        # Page.warm, or left for another page): the newest run comes first.
        self._just_opened = True
        self._rows: list[RunRow] = []

        self.empty = Card()
        empty_state(
            self.empty,
            "message-circle-warning",
            "还没有运行记录",
            "跑过一键日常、周常或单独执行后，这里就能复制那一次的情况。",
        )
        self.body.addWidget(self.empty)

        # The runs at the left, the chosen one at the right.
        self.columns = hbox(None, (0, 0, 0, 0), PAGE_GAP)
        self.list_side = QWidget()
        side = vbox(self.list_side, (0, 0, 0, 0), 0)
        self.list_card = Card()
        list_layout = vbox(self.list_card, (8, 12, 8, 10), 2)
        head = Text("最近 7 天", "h3")
        head.setContentsMargins(12, 0, 0, 0)
        list_layout.addWidget(head)
        self.scroll = ListScroll()
        list_layout.addWidget(self.scroll)
        self.list_layout = vbox(self.scroll.holder, (0, 0, 0, 0), 2)
        side.addWidget(self.list_card)
        side.addStretch(1)
        self.columns.addWidget(self.list_side, 10)

        right = vbox(None, (0, 0, 0, 0), PAGE_GAP)
        self.preview_card = Card()
        preview = vbox(self.preview_card, (18, 13, 18, 14), 12)
        top = hbox(None, (0, 0, 0, 0), 12)
        self.run_title = Text("", "h2", elide=True)
        top.addWidget(self.run_title, 1)
        self.run_took = Text("", "sub")
        top.addWidget(self.run_took)
        preview.addLayout(top)
        self.fault = Alert("bad")
        fault = vbox(self.fault, (14, 9, 14, 10), 3)
        self.fault_why = Text("", "rose", wrap=True)
        self.fault_fix = Text("", "sub", wrap=True)
        fault.addWidget(self.fault_why)
        fault.addWidget(self.fault_fix)
        preview.addWidget(self.fault)
        self.actions = ReportActions(260, wide=True)
        preview.addWidget(self.actions)
        right.addWidget(self.preview_card)
        self.logs_card = LogsReportCard()
        right.addWidget(self.logs_card)
        right.addStretch(1)
        self.columns.addLayout(right, 26)
        self.body.addLayout(self.columns, 1)
        self.column.installEventFilter(self)

    def eventFilter(self, watched, event):
        # The column was laid out anew: where things start is known now.
        if event.type() in (QEvent.Resize, QEvent.LayoutRequest):
            QTimer.singleShot(0, self, self._arrange)
        return super().eventFilter(watched, event)

    def _arrange(self) -> None:
        """The list and the picture take what the window has left."""
        self.scroll.set_room(self.room_under(self.scroll, 10 + SHADOW_MARGINS[3]))
        under = 14 + SHADOW_MARGINS[3] + PAGE_GAP + self.logs_card.sizeHint().height()
        preview = self.actions.preview
        preview.set_room(max(self.LEAST_PICTURE, self.room_under(preview, under)))

    def hideEvent(self, event):
        super().hideEvent(event)
        if not event.spontaneous():  # another page, not a minimized window
            self._just_opened = True

    def refresh(self) -> None:
        records = problem_report.records()
        key = tuple(record.get("path") for record in records)
        newest_first = self._just_opened
        if self.isVisible():
            self._just_opened = False
        if key == self._shown_key:
            return
        self._shown_key = key
        self._records = records
        self.empty.setVisible(not records)
        self.list_side.setVisible(bool(records))
        self.preview_card.setVisible(bool(records))
        clear_layout(self.list_layout)
        self._rows = []
        day = None
        for record in records:
            today = data.day_text(record.get("finished"))
            if today != day:
                day = today
                heading = Text(today, "sub")
                heading.setContentsMargins(12, 6, 0, 0)
                self.list_layout.addWidget(heading)
            row = RunRow(record)
            row.chosen.connect(self._choose)
            self.list_layout.addWidget(row)
            self._rows.append(row)
        paths = [record.get("path") for record in records]
        # A run that ends while the page is open does not take away the one being
        # looked at; one that ended before is what a player comes here for.
        keep = self._chosen in paths and not newest_first
        self._choose(self._chosen if keep else (paths[0] if paths else ""))

    def _choose(self, path: str) -> None:
        changed = path != self._chosen
        self._chosen = path
        for row in self._rows:
            row.set_selected(row.path == path)
        record = next((r for r in self._records if r.get("path") == path), None)
        self._tell(record)
        self.actions.set_record(record)
        if changed:
            fade_in(self.preview_card)

    def _tell(self, record: dict | None) -> None:
        """When it ended and where, why, and what the player can do about it."""
        if record is None:
            return
        clock = data.clock_text(record.get("finished"))
        task = (record.get("problem") or {}).get("task")
        if task:
            self.run_title.set_text(tf("{ended} · 停在「{task}」", ended=clock, task=t(task)))
        else:
            self.run_title.set_text(f"{clock} · {t(record.get('label') or '')}")
        started, finished = record.get("started"), record.get("finished")
        took = finished - started if started and finished else None
        self.run_took.set_text(fmt_clock(took) if took is not None else "")
        why, fix = why_text(record), t(problem_image.fix_text(record))
        fix = "\n".join(line for line in (fix, *problem_image.skip_lines(record)) if line)
        ended = t(problem_image.ended_text(record))
        if not why and record.get("ended") != problem_report.DONE:
            why = ended
        self.fault.setProperty("alert", "bad" if state_of(record) == "fail" else "info")
        repolish(self.fault)
        set_prop(self.fault_why, "role", "rose" if state_of(record) == "fail" else "h3")
        self.fault_why.set_text(why)
        self.fault_fix.set_text(fix)
        self.fault_fix.setVisible(bool(fix))
        self.fault.setVisible(bool(why or fix))
