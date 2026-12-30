"""使用说明's 桌面分身: what this PC needs, how to go in, and what to do when it fails.

Leo 2026-10-14 「綜合之前遇到的桌面分身問題 這樣能引導解答就好」「甚至你左邊
側邊欄多一個好看的教學」: players got stuck on the password (PIN, Microsoft
account), on Windows Hello, on the 远程桌面服务, on an antivirus deleting the
clone program and on 516.  The checks look at this PC and offer the same
fixes as starting there does; the questions beside it give the steps.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from src.ui.shell.guide_page import halves, steps
from src.ui.shell.widgets import (
    Button,
    Heading,
    IconLabel,
    Separator,
    Text,
    fade_in,
    hbox,
    tf,
    vbox,
)
from src.utils import clone_desktop

OK, WARN, BAD = "ok", "warn", "bad"


@dataclass(frozen=True)
class Check:
    label: str
    tone: str
    text: str
    action: str = ""  # 第一次设定 / 帮我打开 / 帮我关掉


def password_text(microsoft: bool | None) -> str:
    """Which password the sign-in box wants."""
    if microsoft:
        return "微软帐号的密码（登录微软网站用的那组），不是 PIN"
    if microsoft is False:
        return "这台电脑的开机密码，不是 PIN"
    return "Windows 帐户的密码，不是 PIN"


def checks(
    *,
    supported: bool,
    removed: bool,
    ready: bool,
    service: str,
    microsoft: bool | None,
    account: str | None,
    hello_only: bool,
) -> list[Check]:
    """This PC, one row per thing players got stuck on."""
    if not supported:
        return [Check("Windows", BAD, "家庭版不能用桌面分身，请用「这台桌面」跑")]
    rows = [Check("Windows", OK, "专业版，可以用")]
    if removed:
        rows.append(Check("分身程序", BAD, "不见了，可能被防毒软件删掉", "第一次设置"))
    elif not ready:
        rows.append(Check("第一次设置", WARN, "还没设置", "第一次设置"))
    else:
        rows.append(Check("第一次设置", OK, "已设置"))
    if service == "missing":
        rows.append(Check("远程桌面服务", BAD, "这台电脑没有（精简版 Windows），不能用"))
    elif service == "disabled":
        rows.append(Check("远程桌面服务", WARN, "被停用了", "帮我打开"))
    else:
        rows.append(Check("远程桌面服务", OK, "正常"))
    shown = (account or "").removeprefix("MicrosoftAccount\\")
    if microsoft:
        rows.append(Check("登录帐户", OK, tf("微软帐户 {name}", name=shown).strip()))
    elif microsoft is False:
        rows.append(Check("登录帐户", OK, tf("本地帐户 {name}", name=shown).strip()))
    else:
        rows.append(Check("登录帐户", WARN, "认不出是哪种帐户"))
    rows.append(Check("要打的密码", OK, password_text(microsoft)))
    if hello_only:
        rows.append(Check("Windows Hello", WARN, "只允许 Windows Hello 登录", "帮我关掉"))
    else:
        rows.append(Check("Windows Hello", OK, "可以用密码登录"))
    return rows


def this_pc() -> list[Check]:
    supported = clone_desktop.supported()
    if not supported:
        return checks(
            supported=False, removed=False, ready=False, service="ok",
            microsoft=None, account=None, hello_only=False,
        )
    return checks(
        supported=True,
        removed=clone_desktop.viewer_removed(),
        ready=clone_desktop.ready(),
        service=clone_desktop.remote_desktop_service(),
        microsoft=clone_desktop.microsoft_account(),
        account=clone_desktop.sign_in_account(),
        hello_only=clone_desktop.hello_only(),
    )


# (question, steps, show the 打开分身文件夹 button)
QUESTIONS = (
    (
        "提示「登录失败」",
        (
            "密码打左边「要打的密码」那组，不是 PIN",
            "平常只用 PIN 或人脸开机：按 Win+L，选钥匙图示，用密码登录电脑一次",
            "再到「今天」选「桌面分身」按「开始」",
        ),
        False,
    ),
    (
        # Remote Desktop's own box (player 2026-11-13).  The clone now closes
        # it and says which of these it is.
        "提示「身份验证错误」「无法连接到本地安全机构」",
        (
            "密码过期：按 Ctrl+Alt+Del，选「更改密码」换一组新密码",
            "公司或学校的电脑：连上公司或学校的网络再试，不行就用一般模式",
            "其他情况照分身跳出的说明做",
        ),
        False,
    ),
    (
        # Windows' own box over the clone for a Microsoft account that only
        # ever signs in with a PIN or face (player 2026-11-30): the password
        # is right but Windows has never checked it.  The clone now does the
        # runas step itself once; these are the same steps by hand.
        "提示「你的凭据不工作」「登录没有成功」（微软帐户）",
        (
            "密码打微软帐户的密码（登录 account.microsoft.com 那组），不是 PIN",
            "按 Win+R，输入 runas /u:MicrosoftAccount\\你的微软邮箱 winver 再按确定",
            "黑色窗口里打一次微软密码（打字不会显示）按 Enter，跳出 Windows 版本窗口就好了",
            "再到「今天」选「桌面分身」按「开始」",
        ),
        False,
    ),
    (
        "提示「连不上桌面分身」（代码 516 等）",
        (
            "关掉工具，重新打开再按一次",
            "重新开机后再试（刚设置完常要重新开机）",
            "还不行：在「开始」按钮上点右键选「终端（管理员）」，输入 sfc /scannow 按 Enter，跑完重新开机",
            "用过系统优化／精简工具或 RDP Wrapper 的电脑，可能不能用",
        ),
        False,
    ),
    (
        "提示「分身程序不见了」",
        (
            "在防毒软件（例如 360、火绒）把分身文件夹设为信任",
            "按左边的「第一次设置」重新建立",
        ),
        True,
    ),
    (
        "「今天」没有「桌面分身」可以选",
        (
            "桌面分身要 Windows 专业版，家庭版没有",
            "请用「这台桌面」跑",
        ),
        False,
    ),
    (
        "帐户没有设密码",
        (
            "没有密码的帐户进不了分身（Windows 的规定）",
            "到 Windows「设置 > 帐户 > 登录选项」加一组密码",
        ),
        False,
    ),
    (
        "还是不行",
        (
            "在左边「回报问题」送出",
            "或把分身文件夹里的 viewer.log 传给我们",
        ),
        True,
    ),
)


class Question(QWidget):
    """A question; a click shows or hides its numbered steps."""

    def __init__(self, question: str, lines, folder_button: bool, on_open=None, parent=None):
        super().__init__(parent)
        self._on_open = on_open
        column = vbox(self, (0, 0, 0, 0), 0)
        self.head = QWidget(self)
        self.head.setCursor(Qt.PointingHandCursor)
        row = hbox(self.head, (0, 9, 0, 9), 8)
        self.arrow = IconLabel("chevron-right", 16, "ink3")
        row.addWidget(self.arrow)
        row.addWidget(Text(question, "h3", wrap=True), 1)
        self.head.mousePressEvent = lambda _e: self.toggle()
        column.addWidget(self.head)
        self.answer = QWidget(self)
        inside = vbox(self.answer, (24, 2, 0, 12), 0)
        steps(inside, lines, 6)
        if folder_button:
            inside.addSpacing(8)
            inside.addWidget(
                Button("打开分身文件夹", "secondary", "folder-open", on_click=open_clone_folder),
                0,
                Qt.AlignLeft,
            )
        self.answer.hide()
        column.addWidget(self.answer)

    def is_open(self) -> bool:
        return not self.answer.isHidden()

    def toggle(self) -> None:
        self.set_open(not self.is_open())

    def set_open(self, on: bool) -> None:
        if on == self.is_open():
            return
        if on and self._on_open is not None:
            self._on_open(self)
        self.answer.setVisible(on)
        self.arrow.set_icon("chevron-down" if on else "chevron-right")
        if on:
            fade_in(self.answer)


def open_clone_folder() -> None:
    try:
        clone_desktop.DATA_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(clone_desktop.DATA_DIR))  # noqa: S606 - the player's own folder
    except (AttributeError, OSError):
        pass


class CloneGuide(QWidget):
    """The 桌面分身 topic of 使用说明 (a page of its own until 2026-12-22)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        vbox(self, (0, 0, 0, 0), 0)
        self._shown: list[Check] | None = None
        left, right = halves(self)

        left.addWidget(Heading("stethoscope", "这台电脑（自动检查）"))
        left.addSpacing(8)
        self.rows = vbox(None, (0, 0, 0, 0), 0)
        left.addLayout(self.rows)
        self.note = Text("", "guide_note", wrap=True)
        self.note.hide()
        left.addWidget(self.note)
        left.addSpacing(22)
        left.addWidget(Heading("list-checks", "第一次怎么用"))
        left.addSpacing(14)
        steps(
            left,
            (
                "在「今天」选「桌面分身」，按「开始」",
                "Windows 确认按「是」",
                "打上面写的密码，勾「记住」",
            ),
            8,
        )
        left.addStretch(1)

        right.addWidget(Heading("circle-alert", "遇到问题（点开看做法）"))
        right.addSpacing(8)
        self.questions: list[Question] = []
        for number, (question, lines, folder) in enumerate(QUESTIONS):
            if number:
                right.addWidget(Separator())
            self.questions.append(Question(question, lines, folder, self._opened))
            right.addWidget(self.questions[-1])
        right.addStretch(1)

    def _opened(self, opened: Question) -> None:
        """One answer at a time keeps the page within the window."""
        for question in self.questions:
            if question is not opened:
                question.set_open(False)

    def refresh(self) -> None:
        found = this_pc()
        if found == self._shown:
            return
        self._shown = found
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for number, check in enumerate(found):
            if number:
                self.rows.addWidget(Separator())
            self.rows.addWidget(self._row(check))

    def _row(self, check: Check) -> QWidget:
        row = QWidget()
        line = hbox(row, (0, 7, 0, 7), 10)
        icon = {OK: "circle-check", WARN: "circle-alert", BAD: "circle-x"}[check.tone]
        line.addWidget(IconLabel(icon, 18, check.tone))
        label = Text(check.label, "h3", wrap=True)
        label.setFixedWidth(118)
        line.addWidget(label)
        line.addWidget(Text(check.text, "guide_note", wrap=True), 1)
        if check.action:
            line.addWidget(
                Button(
                    check.action,
                    "primary",
                    on_click=lambda a=check.action: self._fix(a),
                )
            )
        return row

    def _fix(self, action: str) -> None:
        """The same fixes as starting there makes (one Windows confirmation)."""
        if action == "第一次设置":
            clone_desktop.run_setup()
            done = "设置好后，回来这页看一次"
        elif action == "帮我打开":
            ok = clone_desktop.enable_remote_desktop_service()
            done = (
                "「远程桌面服务」已经打开"
                if ok
                else "没有打开（Windows 的确认按了「否」或改不了）"
            )
        else:
            ok = clone_desktop.turn_off_hello_only()
            done = "已经关掉" if ok else "没有关掉（Windows 的确认按了「否」或改不了）"
        self.note.set_text(done)
        self.note.show()
        self._shown = None
        self.refresh()

