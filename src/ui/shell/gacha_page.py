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
個是剛剛說的」「視覺上要分開來 讓用戶知道是二選一 不要搞混」: two option cards
with a radio dot and 「或」 between them; the one in use is lit, the other faded
(a click on it switches).  Leo 「視窗下面的ssr最少幾張應該只限上面那種模式」:
SSR 至少 sits in the 指定服装 card (the 范围 is all 5★, its count is the SSR
count).
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

from src.ui.shell import actions, clone_flow, data, motion
from src.ui.shell.costume_picker import MAX_CHOSEN, POOL_STAR, ChosenRow, MiniFaces, by_id, pick_costumes
from src.ui.shell.page import Page, pill, set_pill
from src.ui.shell.story_page import Chip, HeroCard, OutlinedCard, SmallCard, Tile, _grid
from src.ui.shell import theme
from src.ui.shell.widgets import Button, Stepper, Text, Toggle, hbox, t, tf, vbox

TASK = "InfiniteGachaTask"


def _keys():
    from src.tasks import InfiniteGachaTask as task_file

    return task_file


class RadioDot(QWidget):
    """A radio circle: filled violet when its option is in use."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on = False
        self.setFixedSize(20, 20)

    def set_on(self, on: bool) -> None:
        if on != self.on:
            self.on = on
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        ring = QRectF(1.5, 1.5, 17, 17)
        colour = theme.color("primary") if self.on else theme.color("ink3")
        painter.setPen(QPen(colour, 1.8))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(ring)
        if self.on:
            painter.setPen(Qt.NoPen)
            painter.setBrush(colour)
            painter.drawEllipse(ring.adjusted(4.5, 4.5, -4.5, -4.5))


class Rule(QWidget):
    """A thin line either side of 「或」."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setPen(QPen(theme.color("line2"), 1))
        painter.drawLine(0, 4, self.width(), 4)


class ModeCard(OutlinedCard):
    """One of the two ways to stop: radio dot + title + what it does; lit
    when in use, faded otherwise; a click anywhere on it picks it."""

    def __init__(self, mode: str, title: str, line: str, on_pick):
        super().__init__()
        self.mode = mode
        self.on = False
        self._on_pick = on_pick
        self.setCursor(Qt.PointingHandCursor)
        self.column = vbox(self, (16, 12, 16, 14), 10)
        self.head = hbox(None, (0, 0, 0, 0), 10)
        self.dot = RadioDot()
        self.head.addWidget(self.dot, 0, Qt.AlignVCenter)
        self.head.addWidget(Text(title, "h3"), 0, Qt.AlignVCenter)
        self.head.addWidget(Text(line, "muted"), 0, Qt.AlignVCenter)
        self.head.addStretch(1)
        self.column.addLayout(self.head)
        self.body_box = QWidget()
        self.body = vbox(self.body_box, (30, 0, 0, 0), 8)
        self.column.addWidget(self.body_box)
        self._fade = QGraphicsOpacityEffect(self.body_box)
        self.body_box.setGraphicsEffect(self._fade)

    def watch_children(self) -> None:
        """A press on anything inside (a slot, the stepper, 选范围) picks
        this card first, then does its own thing."""
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def eventFilter(self, watched, event):
        from PySide6.QtCore import QEvent

        if event.type() == QEvent.MouseButtonPress and not self.on:
            self._on_pick(self.mode)
        return False

    def set_on(self, on: bool) -> None:
        self.on = on
        self.dot.set_on(on)
        self._fade.setOpacity(1.0 if on else 0.45)
        self.update()

    def edge_colour(self):
        return theme.color("primary") if self.on else super().edge_colour()

    def mousePressEvent(self, event):
        if not self.on:
            self._on_pick(self.mode)
        super().mousePressEvent(event)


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
        # What to draw for: one of two ways (Leo 「二選一」), as two option cards.
        self.wanted_card = ModeCard(keys.MODE_WANTED, "指定服装", "最多 5 套，结果里全部都有才停", self.set_mode)
        wanted_top = hbox(None, (0, 0, 0, 0), 10)
        self.count = pill()
        wanted_top.addWidget(self.count, 0, Qt.AlignVCenter)
        wanted_top.addStretch(1)
        wanted_top.addWidget(Text("SSR 至少", "muted"), 0, Qt.AlignVCenter)
        self.ssr = Stepper()
        self.ssr.setRange(0, 10)
        self.ssr.setSpecialValueText(t("不看"))
        self.ssr.setToolTip(t("SSR 设「不看」就只看服装；没选服装就只看 SSR"))
        self.ssr.valueChanged.connect(lambda value: self._save(keys.MIN_SSR_KEY, int(value)))
        wanted_top.addWidget(self.ssr, 0, Qt.AlignVCenter)
        wanted_top.addWidget(Text("张", "muted"), 0, Qt.AlignVCenter)
        self.wanted_card.body.addLayout(wanted_top)
        self.row = ChosenRow(self._remove, empty_slots=MAX_CHOSEN, on_add=self.open_picker)
        self.row.setToolTip(t("结果里这几套全部都有才停"))
        self.wanted_card.body.addWidget(self.row)
        column.addWidget(self.wanted_card)
        either = hbox(None, (24, 0, 24, 0), 12)
        either.addWidget(Rule(), 1, Qt.AlignVCenter)
        either.addWidget(Text("或", "h3"), 0, Qt.AlignVCenter)
        either.addWidget(Rule(), 1, Qt.AlignVCenter)
        column.addLayout(either)
        self.pool_card = ModeCard(keys.MODE_POOL, "范围", "5★ 选几十套都行，抽到其中几张就停", self.set_mode)
        pool_top = hbox(None, (0, 0, 0, 0), 10)
        self.pool_count = pill()
        pool_top.addWidget(self.pool_count, 0, Qt.AlignVCenter)
        pool_top.addStretch(1)
        pool_top.addWidget(Text("至少", "muted"), 0, Qt.AlignVCenter)
        self.pool_min = Stepper()
        self.pool_min.setRange(0, 10)
        self.pool_min.setSpecialValueText(t("不看"))
        self.pool_min.valueChanged.connect(lambda value: self._save(keys.POOL_MIN_KEY, int(value)))
        pool_top.addWidget(self.pool_min, 0, Qt.AlignVCenter)
        pool_top.addWidget(Text("张", "muted"), 0, Qt.AlignVCenter)
        self.pool_button = Button("选范围", "secondary", "pencil", "sm", on_click=self.open_pool_picker)
        pool_top.addWidget(self.pool_button, 0, Qt.AlignVCenter)
        self.pool_card.body.addLayout(pool_top)
        self.pool_faces = MiniFaces(self.open_pool_picker)
        self.pool_card.body.addWidget(self.pool_faces)
        column.addWidget(self.pool_card)
        self.wanted_card.watch_children()
        self.pool_card.watch_children()
        self.now = Text("", "card_desc", wrap=True)
        column.addWidget(self.now)
        self.body.addWidget(hero)

        # Stop rules and the capsule: one line each (「沒有需要那麼長的拉條」).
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
                    SmallCard("refresh-cw", "最多再抽", self.max_draws, "次"),
                    SmallCard("eye", "游戏上的小条", self.bar_toggle),
                ],
                2,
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
        self.both_chip = both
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

            # The picker opens without reading ~190 files; read after the page
            # switch has played (it took ~0.14 s of its frames, 2026-12-16).
            from src.ui.shell.safe import guarded

            QTimer.singleShot(
                motion.DURATION_MS + 100, guarded("costume warm up", costume_picker.warm_up)
            )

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
        self.set_mode(_keys().MODE_WANTED)
        chosen = pick_costumes(self.picked(), self.window())
        if chosen is not None:
            self._set_picked(chosen)

    def mode(self) -> str:
        config = self._config()
        return _keys().stop_mode(config.get(_keys().MODE_KEY) if config else None)

    def set_mode(self, mode: str) -> None:
        if self._busy():
            return
        self._save(_keys().MODE_KEY, mode)
        self._show_mode()

    def _show_mode(self) -> None:
        pool_mode = self.mode() == _keys().MODE_POOL
        self.wanted_card.set_on(not pool_mode)
        self.pool_card.set_on(pool_mode)
        self.refresh()

    def pool(self) -> list[str]:
        config = self._config()
        known = by_id()
        return [
            c
            for c in _keys().pool_costumes(config.get(_keys().POOL_KEY) if config else [])
            if c in known and known[c].star == POOL_STAR
        ]

    def open_pool_picker(self) -> None:
        if self._busy():
            return
        self.set_mode(_keys().MODE_POOL)
        chosen = pick_costumes(self.pool(), self.window(), limit=None)
        if chosen is not None:
            self._save(_keys().POOL_KEY, list(chosen))
            self._show_pool()

    def _show_pool(self) -> None:
        pool = self.pool()
        self.pool_faces.show_ids(pool)
        self.pool_faces.setVisible(bool(pool))
        self.refresh()

    def _show_picked(self) -> None:
        picked = self.picked()
        self.row.show_chosen(picked)
        if hasattr(self, "wanted_card"):
            self.wanted_card.watch_children()  # the slots are new widgets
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
        self._show_picked()
        self._show_pool()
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
        if clone_flow.has_clone_target():
            clone_flow.open_clone(window, task)
            self.refresh()
            return
        if not clone_flow.ready_to_go():
            clone_flow.ask_and_start(window, task)  # first-time setup / sign-in notes
        elif clone_flow.open_clone(window):
            clone_flow.message(window, "分身打开后，在分身窗口进到特别无限抽抽乐、抽一次停在结果页，再按一次「在桌面分身跑」")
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
        if hasattr(self, "both_chip"):
            self.both_chip.setVisible(self.mode() != _keys().MODE_POOL)  # SSR is the five's only
        if hasattr(self, "pool_count"):
            pool = self.pool()
            set_pill(self.pool_count, tf("已选 {n} 套", n=len(pool)), "ok" if self._pool_on() else None)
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
            pool_mode = self.mode() == _keys().MODE_POOL
            self.start_button.set_label(
                "开始抽" if self._ready() else ("先选范围和张数" if pool_mode else "先选服装或 SSR 张数")
            )
            self.start_button.set_kind("primary")
            self.start_button.set_icon_name("play")
            self.start_button.setEnabled(task is not None and self._ready() and actions.can_start())
            text = line
        self.now.set_text(text)
        self.now.setVisible(bool(text))
