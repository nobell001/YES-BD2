"""自动钓鱼: how many casts, selling (一般 fish; 稀有 on a switch), 鱼饵, one start button.

Leo 2026-12-09 「開發釣魚功能 用桌面分身」: its own page in the sidebar, like
无限抽抽乐.  开始钓鱼 runs FishingTask (src/tasks/FishingTask.py) from
主页, the 码头 or the fishing scene; 「在桌面分身跑」 hands it to the tool in
the clone (src/ui/shell/clone_flow.py), like 塔洛斯's.
"""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGraphicsOpacityEffect, QGridLayout, QSizePolicy, QWidget

from src.ui.shell import actions, clone_flow, data
from src.ui.shell.page import Page, pill, set_pill
from src.ui.shell.story_page import Chip, SmallCard
from src.ui.shell.widgets import Button, Card, Select, Stepper, Text, Toggle, hbox, t, tf, vbox

TASK = "FishingTask"


def _keys():
    from src.tasks import FishingTask as task_file

    return task_file


class _FlowGrid(QWidget):
    """Cards in as many columns (up to ``most``) as the width holds: three
    columns pushed the page wider than the window in English / Japanese and
    in a narrow window (12-19 language check), two made the Chinese page
    longer than it needs to be."""

    def __init__(self, cards, most: int):
        super().__init__()
        self._cards = list(cards)
        self._most = max(1, most)
        self._columns = 0
        self._layout = QGridLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(12)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._place(self._most)

    def _need(self) -> int:
        return max((card.minimumSizeHint().width() for card in self._cards), default=1)

    def columns_for(self, width: int) -> int:
        spacing = self._layout.spacing()
        return max(1, min(self._most, (width + spacing) // (self._need() + spacing)))

    def _place(self, columns: int) -> None:
        if columns == self._columns:
            return
        self._columns = columns
        for card in self._cards:
            self._layout.removeWidget(card)
        for column in range(self._most):
            self._layout.setColumnStretch(column, 1 if column < columns else 0)
        for index, card in enumerate(self._cards):
            self._layout.addWidget(card, index // columns, index % columns)

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        hint.setWidth(min(hint.width(), self._need()))
        return hint

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place(self.columns_for(event.size().width()))


class FishingPage(Page):
    interval = 1000

    def __init__(self, parent=None):
        super().__init__("shellFishing", "自动钓鱼", "", parent)
        keys = _keys()

        card = Card()
        column = vbox(card, (22, 20, 22, 20), 14)
        head = hbox(None, (0, 0, 0, 0), 10)
        head.addWidget(Text("钓鱼", "h2"))
        head.addStretch(1)
        self.count_pill = pill()
        head.addWidget(self.count_pill)
        column.addLayout(head)

        self.count = Stepper()
        self.count.setRange(1, keys.COUNT_LIMIT)
        self.count.setSingleStep(10)
        self.count.valueChanged.connect(lambda value: self._save(keys.COUNT_KEY, int(value)))
        self.sell = Toggle(True)
        self.sell.setToolTip(t("背包满了先把一般鱼卖掉再继续钓（稀有、传说鱼看下面的开关；上锁的鱼永远不卖）；关掉就停在那里"))
        self.sell.toggled.connect(lambda on: self._save(keys.SELL_KEY, bool(on)))
        # Leo 12-10: options like the injection tool he showed (清背包, 鱼饵).
        self.sell_rare = Toggle(False)
        self.sell_rare.setToolTip(t("卖鱼时一般鱼之外也卖没上锁的稀有鱼（两颗蓝贝壳）"))
        self.sell_rare.toggled.connect(lambda on: self._save(keys.SELL_RARE_KEY, bool(on)))
        # Leo 12-10 「傳說魚也可能是會滿出來的 你應該開放讓用戶選擇」「且上鎖的不要去動就好」.
        self.sell_legend = Toggle(False)
        self.sell_legend.setToolTip(t("卖鱼时也卖没上锁的传说鱼（三颗彩色贝壳，美人鱼也是传说）；想留的鱼先在游戏里上锁"))
        self.sell_legend.toggled.connect(lambda on: self._save(keys.SELL_LEGEND_KEY, bool(on)))
        self.clear_first = Toggle(False)
        self.clear_first.setToolTip(t("开始钓之前先卖一次鱼（照卖鱼的设定）"))
        self.clear_first.toggled.connect(lambda on: self._save(keys.CLEAR_FIRST_KEY, bool(on)))
        self.bait = Toggle(False)
        self.bait.setToolTip(t("面鱼饵的效果（上钩快 1 秒，15 分钟）没了就在抛竿前用一份；用完就照常钓"))
        self.bait.toggled.connect(lambda on: self._save(keys.BAIT_KEY, bool(on)))
        # Leo 12-11 「可以設定成自動買魚餌 最大量 最少量」.
        self.buy_bait = Toggle(False)
        self.buy_bait.setToolTip(t("面鱼饵少于下面的最少量时，从钓鱼场景的商店用银币（一份 300）买到最多量"))
        self.buy_bait.toggled.connect(lambda on: self._save(keys.BUY_BAIT_KEY, bool(on)))
        self.bait_min = Stepper()
        self.bait_min.setRange(0, keys.BAIT_LIMIT)
        self.bait_min.setSingleStep(10)
        self.bait_min.setToolTip(t("剩下的面鱼饵少于这个数就去买"))
        self.bait_min.valueChanged.connect(lambda value: self._save(keys.BAIT_MIN_KEY, int(value)))
        self.bait_max = Stepper()
        self.bait_max.setRange(1, keys.BAIT_LIMIT)
        self.bait_max.setSingleStep(10)
        self.bait_max.setToolTip(t("买到这么多份（一次最多买 100 份，不够下次再补）"))
        self.bait_max.valueChanged.connect(lambda value: self._save(keys.BAIT_MAX_KEY, int(value)))
        # Leo 12-11 自动买钓竿, 12-19 「每個檔位也可以選擇要不要買」「那你其他檔位的 不能選嗎」.
        self.buy_rod = Toggle(False)
        self.buy_rod.setToolTip(t("银币够时从钓鱼场景的商店买下面各级选好的钓竿，买好就换上；只买比身上最好的更高级的"))
        self.buy_rod.toggled.connect(lambda on: self._save(keys.BUY_ROD_KEY, bool(on)))
        self.buy_rod.toggled.connect(self._show_rod_tiers)
        self.rod_tiers = {}
        for price in keys.rods.TIER_PRICES:
            select = Select()
            for name in keys.ROD_TIER_CHOICES[price]:
                select.addItem(t(name), userData=name)
            select.setMinimumWidth(170)
            select.setToolTip(t("这一级买哪一支，或不买"))
            select.currentIndexChanged.connect(
                lambda index, price=price: self._save(keys.ROD_TIER_KEYS[price], keys.ROD_TIER_CHOICES[price][index])
                if 0 <= index < len(keys.ROD_TIER_CHOICES[price])
                else None
            )
            self.rod_tiers[price] = select
        self.home = Toggle(True)
        self.home.setToolTip(t("钓完从船上回码头再回主页"))
        self.home.toggled.connect(lambda on: self._save(keys.HOME_KEY, bool(on)))
        # Where to fish (Leo 2026-12-09 「每張圖都要釣」): 不换 or one spot.
        self.spot = Select()
        for name in keys.SPOT_CHOICES:
            self.spot.addItem(t(name), userData=name)
        self.spot.setMinimumWidth(150)
        self.spot.setToolTip(t("在哪个钓场钓；不换＝从码头出航就是烟波湖，在钓场开始就留在那里"))
        self.spot.currentIndexChanged.connect(
            lambda index: self._save(keys.SPOT_KEY, keys.SPOT_CHOICES[index]) if 0 <= index < len(keys.SPOT_CHOICES) else None
        )
        self.rod_cards = [SmallCard("coins", tf("{price} 银币的钓竿", price=f"{price:,}"), self.rod_tiers[price]) for price in keys.rods.TIER_PRICES]
        column.addWidget(SmallCard("map-pin", "钓场", self.spot))
        # Leo 12-19 「程式介面要寫 記得先將地圖解鎖」: a locked spot cannot be picked on the game's map.
        self.spot_note = Text("钓场要先在游戏里解锁才能选（没解锁的钓场工具也去不了）", "muted", wrap=True)
        column.addWidget(self.spot_note)
        column.addWidget(
            _FlowGrid(
                [
                    SmallCard("fish", "钓几次", self.count, "次"),
                    SmallCard("coins", "背包满了先卖鱼", self.sell),
                    SmallCard("house", "钓完回主页", self.home),
                    SmallCard("gem", "卖鱼也卖稀有鱼", self.sell_rare),
                    SmallCard("star", "卖鱼也卖传说鱼", self.sell_legend),
                    SmallCard("trash-2", "开始前先清背包", self.clear_first),
                    SmallCard("sparkles", "自动用鱼饵", self.bait),
                    SmallCard("shopping-cart", "自动买鱼饵", self.buy_bait),
                    SmallCard("circle-minus", "鱼饵最少量", self.bait_min, "份"),
                    SmallCard("plus", "鱼饵最多量", self.bait_max, "份"),
                    SmallCard("shopping-cart", "自动买更好的钓竿", self.buy_rod),
                ],
                3,
            )
        )
        column.addWidget(_FlowGrid(self.rod_cards, 4))

        self.start_button = Button("开始钓鱼", "primary", "play", "lg", on_click=self.start)
        self.start_button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        column.addWidget(self.start_button)
        self.start_clone = Button("在桌面分身跑", "secondary", "monitor", on_click=self.start_in_clone)
        self.start_clone.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.start_clone.setToolTip(
            t("纯后台执行：游戏在独立的分身窗口里跑，缩小也照跑；你照常用电脑，鼠标键盘不会被抢")
        )
        self.start_clone.setVisible(clone_flow.available())
        column.addWidget(self.start_clone)
        self.note = Text("从主页、码头或钓鱼场景都能开始", "muted", wrap=True)
        self.note.setAlignment(Qt.AlignHCenter)
        column.addWidget(self.note)
        self.body.addWidget(card)

        chips = hbox(None, (4, 2, 4, 0), 22)
        chips.addWidget(Chip("eye", t("只看画面，不改游戏")))
        chips.addWidget(Chip("refresh-cw", t("卡住会自己恢复接着钓")))
        chips.addWidget(Chip("shield", t("上锁的鱼永远不卖")))
        chips.addStretch(1)
        self.body.addLayout(chips)
        self.body.addStretch(1)
        self._load()

    def task(self):
        return data.task_by_class_name(TASK)

    def _config(self):
        return getattr(self.task(), "config", None)

    def _show_rod_tiers(self, on: bool) -> None:
        """With 自动买更好的钓竿 off its tier cards fade and take no presses
        (Leo 12-19 「取消後 那格介面應該都要淡化 或反白才對」)."""
        for card in getattr(self, "rod_cards", ()):
            card.setEnabled(bool(on))
            effect = card.graphicsEffect()
            if effect is None:
                effect = QGraphicsOpacityEffect(card)
                card.setGraphicsEffect(effect)
            effect.setOpacity(1.0 if on else 0.4)

    def _load(self) -> None:
        keys = _keys()
        config = self._config()
        if config is None:
            return
        self.count.blockSignals(True)
        self.count.setValue(keys.fish_count(config.get(keys.COUNT_KEY, keys.DEFAULT_COUNT)))
        self.count.blockSignals(False)
        self.sell.blockSignals(True)
        self.sell.setChecked(bool(config.get(keys.SELL_KEY, True)))
        self.sell.blockSignals(False)
        self.home.blockSignals(True)
        self.home.setChecked(bool(config.get(keys.HOME_KEY, True)))
        self.home.blockSignals(False)
        for toggle, key in (
            (self.sell_rare, keys.SELL_RARE_KEY),
            (self.sell_legend, keys.SELL_LEGEND_KEY),
            (self.clear_first, keys.CLEAR_FIRST_KEY),
            (self.bait, keys.BAIT_KEY),
            (self.buy_bait, keys.BUY_BAIT_KEY),
            (self.buy_rod, keys.BUY_ROD_KEY),
        ):
            toggle.blockSignals(True)
            toggle.setChecked(bool(config.get(key, False)))
            toggle.blockSignals(False)
        low, high = keys.FishingTask._bait_limits(SimpleNamespace(config=config))
        for stepper, value in ((self.bait_min, low), (self.bait_max, high)):
            stepper.blockSignals(True)
            stepper.setValue(value)
            stepper.blockSignals(False)
        for price, select in self.rod_tiers.items():
            choices = keys.ROD_TIER_CHOICES[price]
            name = str(config.get(keys.ROD_TIER_KEYS[price], keys.ROD_TIER_DEFAULTS[price]))
            select.blockSignals(True)
            select.setCurrentIndex(choices.index(name) if name in choices else choices.index(keys.ROD_TIER_DEFAULTS[price]))
            select.blockSignals(False)
        self._show_rod_tiers(self.buy_rod.isChecked())
        spot = str(config.get(keys.SPOT_KEY, keys.NO_SPOT))
        index = keys.SPOT_CHOICES.index(spot) if spot in keys.SPOT_CHOICES else 0
        self.spot.blockSignals(True)
        self.spot.setCurrentIndex(index)
        self.spot.blockSignals(False)

    def _save(self, key: str, value) -> None:
        config = self._config()
        if config is None or config.get(key) == value:
            return
        config[key] = value
        self.refresh()

    def start(self) -> None:
        task = self.task()
        if task is None:
            return
        actions.start(task, self.window())

    def start_in_clone(self) -> None:
        task = self.task()
        if task is None or data.busy() or clone_flow.busy_in_clone():
            return
        if not clone_flow.ready_to_go():
            clone_flow.ask_and_start(self.window(), task)
        else:
            clone_flow.open_clone(self.window(), task)
        self.refresh()

    def remote(self):
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        if remote is None or remote.name != task.name:
            return None
        return remote

    def refresh(self) -> None:
        task = self.task()
        running = task is not None and task.enabled and data.current_task() is task
        remote = self.remote()
        busy = running or remote is not None
        self.set_sub(t("从主页进入钓鱼，自动抛竿、等鱼上钩、拉竿，钓到设定的次数"))
        if running:
            total = _keys().fish_count(task.config.get(_keys().COUNT_KEY))
            set_pill(self.count_pill, tf("已钓 {n}/{total}", n=getattr(task, "rounds", 0), total=total))
        else:
            set_pill(self.count_pill, t("主页就能开始"))
        self.count.setEnabled(not busy)
        self.sell.setEnabled(not busy)
        self.home.setEnabled(not busy)
        self.start_button.setEnabled(not busy and task is not None and actions.can_start())
        self.start_clone.setVisible(clone_flow.available() and not busy)
        self.start_clone.setEnabled(task is not None and actions.can_start() and not clone_flow.busy_in_clone())
        if remote is not None:
            self.start_button.setText(t("正在桌面分身里钓"))
        elif running:
            self.start_button.setText(t("正在钓鱼"))
        else:
            self.start_button.setText(t("开始钓鱼"))
