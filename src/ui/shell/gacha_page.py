"""无限抽抽乐: pick what to draw for, then one start button.

Leo 2026-12-04: the 3.5 anniversary 「特別無限抽抽樂」 can be redrawn for
free until the player buys a result.  「1用戶在角色庫設定好想要的服裝，抽抽樂
剛好包含這些服裝即停止 2用戶選擇最少的SSR數量，滿足數量即停止 也可以多重設定」:
the page holds the tool's costume list (the same portraits the result page
is matched against, src/tasks/infinite_gacha.py) to tick costumes from, the
least number of SSR, and the most redraws.  开始抽 runs InfiniteGachaTask
on the result page the player left open; it never presses 确定结果/购买.

Player 2026-12-06 (Leo 「做」): 「选择一个想要的范围(几十套服装)，再限制至少
抽到多少件才停止」.  Leo: 「更新後改成二選一 第一個是舊版的指定最多五件服裝 第二
個是剛剛說的」「讓用戶知道是二選一 不要搞混」: one switch, 「全部都有 | 有其中几张」,
and only what belongs to the chosen way under it.  Leo 「視窗下面的ssr最少幾張應該
只限上面那種模式」: SSR 至少 shows with the five (the 范围 is all 5★, its count is
the SSR count).
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget

from src.ui.shell import actions, clone_flow, data, motion, start_place
from src.ui.shell.costume_picker import (
    MAX_CHOSEN,
    POOL_STAR,
    ChosenRow,
    CostumePicker,
    MiniFaces,
    by_id,
)
from src.ui.shell.hero import TALL, ChipButton, Hero, StartBox
from src.ui.shell.page import PAGE_GAP, Page
from src.ui.shell.story_page import BarCard
from src.ui.shell.trade_assets import StepRow, hold
from src.ui.shell.widgets import (
    Card,
    Heading,
    InfoTip,
    OptionRow,
    Segmented,
    Slider,
    Stepper,
    Text,
    fade,
    t,
    tf,
    vbox,
)

TASK = "InfiniteGachaTask"


def _keys():
    from src.tasks import InfiniteGachaTask as task_file

    return task_file


class GachaPage(Page):
    interval = 1500

    def __init__(self, parent=None):
        super().__init__("shellGacha", "无限抽抽乐", "", parent)
        from src.utils import game_status_bar

        keys = _keys()
        self.banner = self.set_hero(Hero("次以内，抽到就停", "gacha", TALL))
        self.banner.add_chip(ChipButton("绝不按购买", "shield", hint="抽到想要的就停，购买你自己按"))
        self.first_chip = self.banner.add_chip(ChipButton("先停在结果页再开始", "play"))
        self.stop_chip = self.banner.add_chip(ChipButton("", "keyboard"))
        self.now = self.banner.add_chip(ChipButton("", "info"))
        self.now.hide()
        self.start_box = self.banner.set_start(StartBox("开始抽", self.toggle, self.toggle))
        self.start_button = self.start_box.button

        # What to draw for and when to stop.
        card = Card()
        column = vbox(card, (18, 12, 18, 10), 10)
        head = Heading("star", "想要的服装")
        self.count = Text("", "muted")
        head.layout().insertWidget(2, self.count)
        self.mode_switch = head.add(
            Segmented(
                (keys.MODE_WANTED, keys.MODE_POOL),
                self.mode(),
                labels={keys.MODE_WANTED: "全部都有", keys.MODE_POOL: "有其中几张"},
            )
        )
        self.mode_switch.changed.connect(self.set_mode)
        self.mode_tip = head.add(InfoTip(""))
        column.addWidget(head)
        self.row = ChosenRow(self._remove, self.focus_picker)
        column.addWidget(self.row)
        self.pool_faces = MiniFaces(self._remove)
        column.addWidget(self.pool_faces)
        self.none_yet = Text("在右边选服装，几十套都行", "muted", wrap=True)
        column.addWidget(self.none_yet)

        rows = QWidget()
        lines = vbox(rows, (0, 2, 0, 0), 0)
        self.ssr = Stepper()
        self.ssr.setRange(0, 10)
        self.ssr.setSpecialValueText(t("不看"))
        self.ssr.valueChanged.connect(lambda value: self._save(keys.MIN_SSR_KEY, int(value)))
        # Leo 2026-12-04 「ssr至少 和 選中的服裝 兩個都滿足 才會停下」 (judge() is AND).
        self.ssr_row = OptionRow(
            "SSR 至少",
            self.ssr,
            t("服装和 SSR 都满足才停") + "\n" + t("SSR 设「不看」就只看服装；没选服装就只看 SSR"),
            unit="张",
        )
        lines.addWidget(self.ssr_row)
        self.pool_min = Stepper()
        self.pool_min.setRange(0, 10)
        self.pool_min.setSpecialValueText(t("不看"))
        self.pool_min.valueChanged.connect(lambda value: self._save(keys.POOL_MIN_KEY, int(value)))
        self.pool_row = OptionRow("至少几张", self.pool_min, unit="张")
        lines.addWidget(self.pool_row)
        self.max_draws = Slider()
        self.max_draws.setRange(10, 3000)
        self.max_draws.setSingleStep(10)
        self.max_draws.valueChanged.connect(lambda value: self._save(keys.MAX_DRAWS_KEY, int(value)))
        lines.addWidget(OptionRow("最多再抽", self.max_draws, unit="次", grow=True))
        self.bar_card = BarCard(game_status_bar.GACHA_KEY)
        lines.addWidget(self.bar_card)
        column.addWidget(rows)

        self.picker = CostumePicker()
        self.picker.changed.connect(self._picked_changed)

        pair, row = hold(StepRow, least=(400, 380), share=(1.0, 1.0), spacing=PAGE_GAP, fill=1)
        row.addWidget(card)
        row.addWidget(self.picker)
        self.body.addWidget(pair, 1)
        start_place.changes.changed.connect(lambda _place: self.isVisible() and self.refresh())
        self._load()

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_warmed", False):
            self._warmed = True
            from src.ui.shell import costume_picker

            # ~190 files, read after the page switch has played (it took
            # ~0.14 s of its frames, 2026-12-16).
            from src.ui.shell.safe import guarded

            QTimer.singleShot(
                motion.DURATION_MS + 100,
                guarded("costume warm up", lambda: costume_picker.warm_up(self.picker.update)),
            )
        elif not self._busy():
            self._open_picker()  # 还原 goes back to what it was on coming here

    # ---- settings -------------------------------------------------------

    def task(self):
        return data.task_by_class_name(TASK)

    def _config(self):
        task = self.task()
        return getattr(task, "config", None)

    def _save(self, key: str, value) -> None:
        config = self._config()
        if config is None or config.get(key) == value:
            return
        config[key] = value
        self.refresh()

    def picked(self) -> list[str]:
        config = self._config()
        known = by_id()
        return [c for c in _keys().wanted_costumes(config.get(_keys().WANTED_KEY) if config else []) if c in known]

    def _picked_changed(self, chosen: list[str]) -> None:
        keys = _keys()
        if self._busy():
            self._open_picker()
            return
        self._save(keys.POOL_KEY if self.mode() == keys.MODE_POOL else keys.WANTED_KEY, list(chosen))
        self._show_picked()

    def _remove(self, costume_id: str) -> None:
        if not self._busy() and costume_id in self.picker.chosen:
            self.picker.toggle(costume_id)

    def focus_picker(self) -> None:
        """A press on a free place: the costumes are beside it, ready to search."""
        self.ensureWidgetVisible(self.picker)
        self.picker.search.setFocus()

    def _open_picker(self) -> None:
        if self.mode() == _keys().MODE_POOL:
            self.picker.open(self.pool(), None)
        else:
            self.picker.open(self.picked(), MAX_CHOSEN)

    def mode(self) -> str:
        config = self._config()
        return _keys().stop_mode(config.get(_keys().MODE_KEY) if config else None)

    def set_mode(self, mode: str) -> None:
        if not self._busy():
            self._save(_keys().MODE_KEY, mode)
        self._show_mode()

    def _show_mode(self) -> None:
        pool_mode = self.mode() == _keys().MODE_POOL
        self.mode_switch.set_value(self.mode())
        self.mode_tip.set_hint(
            "5★ 选几十套都行，抽到其中几张就停" if pool_mode else "最多 5 套，结果里全部都有才停"
        )
        self.row.setVisible(not pool_mode)
        self.ssr_row.setVisible(not pool_mode)
        self.pool_row.setVisible(pool_mode)
        self._open_picker()
        self._show_picked()

    def pool(self) -> list[str]:
        config = self._config()
        known = by_id()
        return [
            c
            for c in _keys().pool_costumes(config.get(_keys().POOL_KEY) if config else [])
            if c in known and known[c].star == POOL_STAR
        ]

    def _show_picked(self) -> None:
        pool_mode = self.mode() == _keys().MODE_POOL
        if pool_mode:
            self.pool_faces.show_ids(self.pool())
        else:
            self.row.show_chosen(self.picked())
        self.pool_faces.setVisible(pool_mode and bool(self.pool()))
        self.none_yet.setVisible(pool_mode and not self.pool())
        self.refresh()

    def _busy(self) -> bool:
        task = self.task()
        return task is not None and data.current_task() is task

    def _load(self) -> None:
        keys = _keys()
        config = self._config()
        self.ssr.setValue(keys.min_ssr(config.get(keys.MIN_SSR_KEY) if config else 0))
        self.max_draws.setValue(keys.max_draws(config.get(keys.MAX_DRAWS_KEY) if config else keys.DEFAULT_MAX_DRAWS))
        self.pool_min.setValue(keys.pool_min(config.get(keys.POOL_MIN_KEY) if config else 0))
        self._show_mode()

    # ---- run ------------------------------------------------------------

    def remote(self):
        """The 抽抽乐 run in the 桌面分身 (seen from outside), else None."""
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        if remote is None or remote.name != task.name:
            return None
        return remote

    def toggle(self) -> None:
        task = self.task()
        if task is None:
            return
        if self.remote() is not None:
            clone_flow.log_remote_press("stop", "无限抽抽乐页")
            clone_flow.remote_control("stop")
        elif self._busy():
            actions.stop(task)
        elif self.start_box.in_clone():
            self.start_in_clone()
        elif self._ready():
            actions.start(task, self.window(), here=True)
        self.refresh()

    def start_in_clone(self) -> None:
        """The game in the clone must already sit on the result page: a tool
        open there and free takes the run; else the clone opens first and the
        player goes to the result page there, then presses this again."""
        task = self.task()
        window = self.window()
        if task is None or not self._ready() or data.busy() or clone_flow.busy_in_clone():
            return
        if clone_flow.hand_to_clone(window, task):
            self.refresh()
            return
        if not clone_flow.ready_to_go():
            clone_flow.ask_and_start(window, task)  # first-time setup / sign-in notes
        elif clone_flow.open_clone(window):
            clone_flow.message(window, "分身打开后，在分身窗口进到特别无限抽抽乐、抽一次停在结果页，再按一次「开始抽」")
        self.refresh()

    def _pool_on(self) -> bool:
        return bool(self.pool()) and self.pool_min.value() > 0

    def _ready(self) -> bool:
        if self.mode() == _keys().MODE_POOL:
            return self._pool_on()
        return bool(self.picked()) or self.ssr.value() > 0

    def _stop_key_text(self) -> str:
        # Leo 2026-12-04 「設定頁要提醒哪個鍵中止」: the key set in 设置 (F10 unless changed).
        from src.ui.shell import hotkeys

        stop = hotkeys.keys().get(hotkeys.STOP, hotkeys.NONE)
        return t("停止键已关闭") if stop == hotkeys.NONE else tf("按 {key} 停止", key=stop)

    def refresh(self) -> None:
        if not hasattr(self, "picker"):
            return  # a saved value set while the page is still being built
        self.bar_card.refresh()  # the capsule's own eye may have hidden it
        self.stop_chip.set_text(self._stop_key_text())
        task = self.task()
        remote = self.remote()
        busy = self._busy() or remote is not None
        keys = _keys()
        pool_mode = self.mode() == keys.MODE_POOL
        in_clone = self.start_box.in_clone()
        self.start_box.set_busy(busy)
        self.first_chip.set_hint(
            "游戏在独立的分身窗口里抽，你照常用电脑；先在分身窗口里停在抽抽乐结果页"
            if in_clone
            else "先进到特别无限抽抽乐、抽一次，停在结果页"
        )
        self.first_chip.setVisible(not busy)
        if pool_mode:
            self.count.set_text(tf("{n} 套", n=len(self.pool())))
        else:
            self.count.set_text(f"{len(self.picked())} / {MAX_CHOSEN}")
        # Nothing to choose while it draws; the steppers count for the next run.
        for part in (self.picker, self.mode_switch, self.row, self.pool_faces):
            if part.isEnabled() == busy:
                fade(part, not busy)
        info = getattr(remote if remote is not None else task, "info", None) or {}
        line = str(info.get("上次结果") or "")
        done, _, total = str(info.get("已重抽") or "").partition("/")
        if busy:
            self.banner.set_title("抽取中")
            self.banner.set_number(done or None, f"/ {total}" if total else "")
            self.start_button.set_label("停止抽")
            self.start_button.set_icon_name("square")
            self.start_button.setEnabled(True)
        else:
            self.banner.set_title("次以内，抽到就停")
            self.banner.set_number(int(self.max_draws.value()))
            self.start_button.set_label(
                "开始抽" if self._ready() else ("先选范围和张数" if pool_mode else "先选服装或 SSR 张数")
            )
            self.start_button.set_icon_name("play")
            free = actions.can_start() and not (in_clone and clone_flow.busy_in_clone())
            self.start_button.setEnabled(task is not None and self._ready() and free)
            if done and line:
                line = f"{t('已重抽')} {done} · {line}"
        self.now.set_text(line)
        self.now.set_hint(line)  # cut short in a narrow window
        self.now.setVisible(bool(line))
