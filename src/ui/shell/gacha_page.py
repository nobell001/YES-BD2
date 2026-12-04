"""无限抽抽乐: pick what to draw for, then one start button.

Leo 2026-12-04: the 3.5 anniversary 「特別無限抽抽樂」 can be redrawn for
free until the player buys a result.  「1用戶在角色庫設定好想要的服裝，抽抽樂
剛好包含這些服裝即停止 2用戶選擇最少的SSR數量，滿足數量即停止 也可以多重設定」:
the page holds the tool's costume list (the same portraits the result page
is matched against, src/tasks/infinite_gacha.py) to tick costumes from, the
least number of SSR, and the most redraws.  开始抽 runs InfiniteGachaTask
on the result page the player left open; it never presses 确定结果/购买.
"""

from __future__ import annotations

from PySide6.QtCore import Qt

from src.ui.shell import actions, clone_flow, data
from src.ui.shell.costume_picker import MAX_CHOSEN, ChosenRow, by_id, pick_costumes
from src.ui.shell.page import Page, pill, set_pill
from src.ui.shell.story_page import Chip, HeroCard, SmallCard, Tile, _grid
from src.ui.shell.widgets import Button, Stepper, Text, Toggle, hbox, t, tf, vbox

TASK = "InfiniteGachaTask"


def _keys():
    from src.tasks import InfiniteGachaTask as task_file

    return task_file


class GachaPage(Page):
    interval = 1500

    def __init__(self, parent=None):
        super().__init__("shellGacha", "无限抽抽乐", "", parent)
        keys = _keys()
        self.set_sub(t("抽到想要的就停，购买你自己按"))

        # The hero: name and state, the five places, the two starts.
        hero = HeroCard()
        column = vbox(hero, (26, 22, 26, 22), 16)
        top = hbox(None, (0, 0, 0, 0), 14)
        top.addWidget(Tile("roulette", 52, hero=True), 0, Qt.AlignVCenter)
        names = vbox(None, (0, 0, 0, 0), 6)
        names.addWidget(Text("特别无限抽抽乐", "h1"))
        pills = hbox(None, (0, 0, 0, 0), 6)
        self.state = pill()
        pills.addWidget(self.state)
        self.count = pill()
        pills.addWidget(self.count)
        pills.addStretch(1)
        names.addLayout(pills)
        top.addLayout(names, 1)
        # Leo 2026-12-04 「點下去他直接說是用桌面分身跑 應該要讓人選」: 开始抽
        # draws in the game on this desktop; 「在桌面分身跑」 is the other choice.
        self.start_button = Button("开始抽", "primary", "play", "lg", on_click=self.toggle)
        self.start_clone = Button("在桌面分身跑", "secondary", "monitor", on_click=self.start_in_clone)
        self.start_clone.setToolTip(
            t("游戏在独立的分身窗口里抽，你照常用电脑；先在分身窗口里停在抽抽乐结果页")
        )
        starts = vbox(None, (0, 0, 0, 0), 6)
        starts.addWidget(self.start_button)
        starts.addWidget(self.start_clone)
        top.addLayout(starts, 0)
        column.addLayout(top)
        # What to draw for: five places, + opens the 魔兽-style picker.
        self.row = ChosenRow(self._remove, empty_slots=MAX_CHOSEN, on_add=self.open_picker)
        self.row.setToolTip(t("结果里这几套全部都有才停"))
        column.addWidget(self.row)
        self.now = Text("", "card_desc", wrap=True)
        column.addWidget(self.now)
        self.body.addWidget(hero)

        # Stop rules and the capsule: one line each (「沒有需要那麼長的拉條」).
        self.ssr = Stepper()
        self.ssr.setRange(0, 10)
        self.ssr.setSpecialValueText(t("不看"))
        self.ssr.valueChanged.connect(lambda value: self._save(keys.MIN_SSR_KEY, int(value)))
        self.max_draws = Stepper()
        self.max_draws.setRange(10, 3000)
        self.max_draws.setSingleStep(10)
        self.max_draws.valueChanged.connect(lambda value: self._save(keys.MAX_DRAWS_KEY, int(value)))
        from src.utils import game_status_bar

        self.bar_toggle = Toggle(game_status_bar.shown(game_status_bar.GACHA_KEY))
        self.bar_toggle.setToolTip(t("游戏上显示小条；小条右边的眼睛也能把它藏起来"))
        self.bar_toggle.toggled.connect(lambda on: game_status_bar.set_shown(game_status_bar.GACHA_KEY, on))
        self.body.addWidget(
            _grid(
                [
                    SmallCard("star", "SSR 至少", self.ssr, "张"),
                    SmallCard("refresh-cw", "最多再抽", self.max_draws, "次"),
                    SmallCard("eye", "游戏上的小条", self.bar_toggle),
                ],
                3,
            )
        )

        # 要知道 as three short chips (「也不需要那麼多小字」).
        chips = hbox(None, (4, 2, 4, 0), 22)
        # Leo 2026-12-04 「ssr至少 和 選中的服裝 兩個都滿足 才會停下」 (judge() is AND).
        both = Chip("list-checks", t("服装和 SSR 都满足才停"))
        both.setToolTip(t("SSR 设「不看」就只看服装；没选服装就只看 SSR"))
        chips.addWidget(both)
        chips.addWidget(Chip("play", t("先停在结果页再开始")))
        chips.addWidget(Chip("shopping-cart", t("不会按购买")))
        self.stop_chip = Chip("square", "")
        chips.addWidget(self.stop_chip)
        chips.addStretch(1)
        self.body.addLayout(chips)
        self.body.addStretch(1)
        self._load()

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_warmed", False):
            self._warmed = True
            from src.ui.shell import costume_picker

            costume_picker.warm_up()  # the picker opens without reading ~190 files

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

    def _set_picked(self, picked: list[str]) -> None:
        self._save(_keys().WANTED_KEY, list(picked))
        self._show_picked()

    def _remove(self, costume_id: str) -> None:
        if self._busy():
            return
        self._set_picked([c for c in self.picked() if c != costume_id])

    def open_picker(self) -> None:
        if self._busy():
            return
        chosen = pick_costumes(self.picked(), self.window())
        if chosen is not None:
            self._set_picked(chosen)

    def _show_picked(self) -> None:
        picked = self.picked()
        self.row.show_chosen(picked)
        self.refresh()

    def _busy(self) -> bool:
        task = self.task()
        return task is not None and data.current_task() is task

    def _load(self) -> None:
        keys = _keys()
        config = self._config()
        self.ssr.setValue(keys.min_ssr(config.get(keys.MIN_SSR_KEY) if config else 0))
        self.max_draws.setValue(keys.max_draws(config.get(keys.MAX_DRAWS_KEY) if config else keys.DEFAULT_MAX_DRAWS))
        self._show_picked()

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
        elif self._ready():
            actions.start(task, self.window(), here=True)
        self.refresh()

    def start(self) -> None:
        task = self.task()
        if task is None or self._busy() or not self._ready():
            return
        actions.start(task, self.window(), here=True)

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
            clone_flow.message(window, "分身打开后，在分身窗口进到特别无限抽抽乐、抽一次停在结果页，再按一次「在桌面分身跑」")
        self.refresh()

    def _ready(self) -> bool:
        return bool(self.picked()) or self.ssr.value() > 0

    def _stop_key_text(self) -> str:
        # Leo 2026-12-04 「設定頁要提醒哪個鍵中止」: the key set in 设置 (F10 unless changed).
        from src.ui.shell import hotkeys

        stop = hotkeys.keys().get(hotkeys.STOP, hotkeys.NONE)
        return t("停止键已关闭") if stop == hotkeys.NONE else tf("按 {key} 停止", key=stop)

    def refresh(self) -> None:
        from src.utils import game_status_bar

        if hasattr(self, "bar_toggle"):
            # The capsule's own eye may have hidden it; the key may have changed in 设置.
            self.bar_toggle.set_checked_quietly(game_status_bar.shown(game_status_bar.GACHA_KEY))
            self.stop_chip.set_text(self._stop_key_text())
        task = self.task()
        busy = self._busy() or self.remote() is not None
        picked = self.picked()
        self.start_clone.setVisible(clone_flow.available() and not busy)
        self.start_clone.setEnabled(
            task is not None and self._ready() and actions.can_start() and not clone_flow.busy_in_clone()
        )
        set_pill(self.count, tf("想要 {n}/{max}", n=len(picked), max=MAX_CHOSEN), "ok" if picked else None)
        info = (getattr(task, "info", {}) or {}) if task is not None else {}
        line = str(info.get("上次结果") or "")
        done = str(info.get("已重抽") or "")
        if busy:
            set_pill(self.state, t("抽取中"), "ok")
            self.start_button.set_label("停止抽")
            self.start_button.set_kind("danger")
            self.start_button.set_icon_name("square")
            self.start_button.setEnabled(True)
            text = " · ".join(p for p in (f"{t('已重抽')} {done}" if done else "", line) if p)
        else:
            set_pill(self.state, t("没在抽"))
            self.start_button.set_label("开始抽" if self._ready() else "先选服装或 SSR 张数")
            self.start_button.set_kind("primary")
            self.start_button.set_icon_name("play")
            self.start_button.setEnabled(task is not None and self._ready() and actions.can_start())
            text = line
        self.now.set_text(text)
        self.now.setVisible(bool(text))
