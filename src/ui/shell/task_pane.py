"""The settings beside the task list on 今天: one item's switch, last time,
last seven days and its own settings (it was the 任务设定 page until
Leo 2026-12-22 made the two one page)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from src.ui.shell import data
from src.ui.shell.config_form import ConfigForm
from src.ui.shell.widgets import (
    Alert,
    Button,
    Heading,
    IconLabel,
    MiniButton,
    OptionRow,
    Segmented,
    Text,
    Toggle,
    WeekDots,
    attach_hint,
    clear_layout,
    fade_in,
    fmt_clock,
    hbox,
    t,
    vbox,
)

# Items whose settings live on their own page: (page, the button's words).
OWN_PAGES = {
    "MapTradeTask": ("trade", "跑商设置"),
    "MapCollectionTask": ("map", "选卡带"),
    "GatherTask": ("gather", "采集设置"),
}
# Settings of an OWN_PAGES task that are also changed right here (Leo
# 2026-10-20: 跑图's 技能间隔 「任務設定裡也要可以讓用戶調整」).
OWN_PAGE_KEYS = {
    "MapCollectionTask": ("技能间隔秒数",),
    "GatherTask": ("采矿", "砍树", "小树等长大再砍"),
}

# Settings shown on a task but kept on another: (owner task name, key, label).
BORROWED_KEYS = {
    "StealTask": ("每周跑图", "跑图时顺便偷窃", "和跑图一起偷"),
}

SETTLE_TEXT = (
    "游戏「每日结算」页上的几项放在一起，一键日常一开始就跑：快速狩猎设好次数后按一键进行，"
    "免费抽抽乐、收菜、任务奖励一起领，抽到的装备后面给烂装分解。"
    "任务奖励留到最后再看一次，后面完成的任务也领得到。"
)
# One line under the item's name; the task's own longer words are the hover
# note of it.
IN_SHORT = {
    "每日结算": "先设好快速狩猎，再按一键进行，抽抽乐、收菜、任务奖励一起领",
    "公会、小屋、酒馆": "公会签到，再进一次我的小屋",
    "自动PVP": "用自动战斗打完设置的场数",
    "活动每日战斗": "没通关的先打，都通关后快速战斗。绝不补充 AP",
    "救赎之塔": "走到祭坛，快速战斗打满",
    "末日之书": "每周一次，不消耗资源",
    "爛装强化分解": "只拆 R 和角色专用 SR。上锁、穿戴中、已强化的和 UR 都不碰",
    "每日精炼一次": "挑一件精炼值低于 24 的装备，只精炼一次",
    "制作装备": "每周一次，只做 N 装备，做完自动分解",
    "亲密度谈心": "LV20 的谈到 15/15，其他每天 3 次，自动选对答案",
    "跑商": "买、做料理、卖，一次跑完",
    "领取通行证": "有红点的通行证全部领取，绝不购买",
    "格鲁Talk": "每天 3 次免费相遇，顺便领常客满 3 次的钻石，绝不花钻石",
    "领取免费钻石": "只按写着「免费」的礼包",
    "领取邮件": "一键领取全部邮件",
    "领取活动奖励": "哪里有红点就领哪里，付费页面不碰",
    "领取人气投票": "活动期间领投票券，结束就跳过",
    "每周跑图": "每天最多 7 张，一周跑完全部卡带",
    "自动采集": "领地的矿和树采一轮就回主页，不花任何东西",
    "偷窃": "每周一次，每个会偷窃的角色各偷一次",
}
FIRST, LAST = "最先跑", "最后跑"


def borrowed_form(task) -> ConfigForm | None:
    """A setting kept on another task but chosen here: 偷窃's 和跑图一起偷
    is 每周跑图's 跑图时顺便偷窃 (Leo 2026-12-07 「偷竊設定裡選擇要不要
    和跑圖一起」)."""
    borrowed = BORROWED_KEYS.get(type(task).__name__)
    if borrowed is None:
        return None
    owner_name, key, label = borrowed
    owner = data.task_by_name(owner_name)
    if owner is None or key not in owner.config:
        return None
    return ConfigForm(owner, keys=[key], labels={key: label})


class TaskPane(QWidget):
    """One item of the list (a ``data.Child``)."""

    def __init__(
        self,
        navigate: Callable[[str], None],
        on_include: Callable[[str, bool], None],
        on_run: Callable[[str], None],
        on_report: Callable[[], None],
        on_changed: Callable[[], None],
        parent=None,
    ):
        super().__init__(parent)
        self._navigate = navigate
        self._on_include = on_include
        self._on_run = on_run
        self._on_changed = on_changed
        self.child: data.Child | None = None
        self.form: ConfigForm | None = None
        self.forms: dict[str, ConfigForm] = {}
        self.order: Segmented | None = None
        whole = vbox(self, (0, 0, 0, 0), 0)

        self.head = Heading("circle-dashed", "")
        self.reset_button = MiniButton("rotate-ccw", "恢复默认", self.reset, 24, "ink3")
        # Right after the name and its ⓘ, before the free room.
        self.head.row.insertWidget(3, self.reset_button)
        self.clock_icon = IconLabel("clock", 15, "ink3")
        self.clock = Text("", "muted")
        for part in (self.clock_icon, self.clock):
            attach_hint(part, t("上次用时"))
            self.head.add(part)
        self.week = WeekDots()
        self.head.add(self.week)
        self.include = Toggle(True)
        attach_hint(self.include, t("关掉后只能在这里单独跑"))
        self.include.toggled.connect(self._included)
        self.head.add(self.include)
        whole.addWidget(self.head)

        self.about = Text("", "muted", wrap=True)
        self.about.setContentsMargins(0, 6, 0, 10)
        whole.addWidget(self.about)

        # Today's run of it did not finish: why, and what to press.
        self.fault = Alert("bad")
        fault = vbox(self.fault, (14, 10, 14, 12), 8)
        self.fault_text = Text("", "sub", wrap=True)
        fault.addWidget(self.fault_text)
        buttons = hbox(None, (0, 0, 0, 0), 8)
        self.again = Button("重跑", "primary", "rotate-ccw", "sm", on_click=self._again)
        buttons.addWidget(self.again)
        self.report = Button("一键回报到 GitHub", "secondary", "send", "sm", on_click=on_report)
        buttons.addWidget(self.report)
        buttons.addStretch(1)
        fault.addLayout(buttons)
        self.fault.hide()
        whole.addWidget(self.fault)

        self.body = QWidget()
        self.parts = vbox(self.body, (0, 0, 0, 0), 0)
        whole.addWidget(self.body)
        whole.addStretch(1)

    # ------------------------------------------------------------ show

    def show_child(self, child: data.Child, can_run: bool, why: str | None = None) -> None:
        if self.child is None or child.key != self.child.key:
            self.child = child
            self._build(child)
            fade_in(self.body)
        self.child = child
        record = data.child_record(child) or {}
        duration = record.get("duration")
        for part in (self.clock_icon, self.clock):
            part.setVisible(bool(duration))
        self.clock.set_text(fmt_clock(duration) if duration else "")
        self.week.set_days(data.child_recent_days(child))
        self.include.set_checked_quietly(bool(child.included))
        self.fault.setVisible(why is not None)
        if why is not None:
            self.fault_text.set_text(why or "今天没做完")
            self.again.setEnabled(can_run)
        if self.order is not None:
            self.order.set_value(FIRST if data.map_first() else LAST)
            self.order.setEnabled(not data.busy())
        for form in self.forms.values():
            form.sync()

    def _build(self, child: data.Child) -> None:
        clear_layout(self.parts)
        self.form = None
        self.forms = {}
        self.order = None
        self.head.set_icon(child.icon)
        self.head.set_text(child.short)
        long = SETTLE_TEXT if child.parts else str(getattr(child.task, "description", "") or "")
        short = IN_SHORT.get(child.key, long)
        self.about.set_text(short)
        self.about.setVisible(bool(short))
        self.head.tip.set_hint(long if long != short else "")

        for part in data.card_parts(child):
            task = part.task
            if part.key == "每周跑图":
                self.order = Segmented((FIRST, LAST), FIRST if data.map_first() else LAST)
                self.order.changed.connect(self._ordered)
                self.parts.addWidget(OptionRow("跑图顺序", self.order))
            if task is None:
                continue
            own = OWN_PAGES.get(type(task).__name__)
            if own is not None:
                keys = [k for k in OWN_PAGE_KEYS.get(type(task).__name__, ()) if k in task.config]
                form = ConfigForm(task, keys=keys)
            else:
                form = ConfigForm(task, skip=("启用",))
            borrowed = borrowed_form(task)
            if borrowed is not None:
                self.parts.addWidget(borrowed)
                self.forms[f"{part.key}/borrowed"] = borrowed
            if form.is_empty():
                form.deleteLater()
            else:
                self.parts.addWidget(form)
                self.forms[part.key] = form
            if own is not None:
                page_key, words = own
                row = OptionRow("", None)
                row.row.addWidget(
                    Button(
                        words,
                        "secondary",
                        "chevron-right",
                        on_click=lambda key=page_key: self._navigate(key),
                    ),
                    0,
                    Qt.AlignVCenter,
                )
                self.parts.addWidget(row)
        self.form = next(iter(self.forms.values()), None)
        self.reset_button.setVisible(bool(self.forms))

    # ------------------------------------------------------------ presses

    def reset(self) -> None:
        """恢复默认: this item's own settings."""
        for form in self.forms.values():
            form.reset()

    def _included(self, on: bool) -> None:
        if self.child is not None:
            self._on_include(self.child.key, on)

    def _again(self) -> None:
        if self.child is not None:
            self._on_run(self.child.key)

    def _ordered(self, value: str) -> None:
        if not data.set_map_first(value == FIRST) and self.order is not None:
            self.order.set_value(FIRST if data.map_first() else LAST)
        self._on_changed()
