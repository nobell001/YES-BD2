"""魂之盘: which boards, how many runs, one start button, and which are cleared.

Leo 2026-12-25 「現在有人會做自動魂之盤 … 你能開發嗎」「要確保都能通關 可能要多測幾次」.
The run itself is src/tasks/SoulWagerTask.py; its last fights are read from the
file it keeps, so a run in the 桌面分身 shows here too.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtWidgets import QBoxLayout, QGridLayout, QWidget

from src.tasks.soul_wager import run_state, token_shop
from src.tasks.soul_wager.teams import season
from src.ui.shell import actions, clone_flow, data, hero_art, start_place, theme
from src.ui.shell.hero import TALL, ChipButton, Hero, StartBox
from src.ui.shell.page import Page
from src.ui.shell.talos_page import StageTile
from src.ui.shell.widgets import (
    Card,
    CheckBox,
    Heading,
    IconLabel,
    OptionRow,
    Stepper,
    SwitchRow,
    Text,
    attach_hint,
    grid_container,
    hbox,
    t,
    tf,
    vbox,
)

TASK = "SoulWagerTask"
TITLE = "魂之盘"
HOW = (
    "工具自己买单位、摆棋盘、升级、开战，一盘接一盘打到全部通关。"
    "只花盘里发的金币，不消耗体力和钻石。\n"
    "你自己打到一半的盘不会动；工具打到一半停下，下次会接着打。"
)
# Leo 2026-12-27 「要稍微明顯一點寫，因為魂之盤是隨機發牌，有可能會通關失敗，會一直嘗試
# 到通關，但就算高難度的關卡也有6成以上通關率」.  Live, 繁中 and 简中, up to 12-27:
# 蜥蜴人巢穴 16 of 26 runs, 废弃据点2 15 of 22.
# His words, as he typed them (「提醒就用我打的字就好了」).
LUCK = "魂之盘是随机发牌，有可能会通关失败，会一直尝试到通关，但就算高难度的关卡也有6成以上通关率"
MOST_RUNS = 50
SIDE_BY_SIDE = 860  # px of the two cards together
PICK = "全部亮着：照顺序打还没通关的。按一盘只打那一盘，再按一下回到全部。"
# The banner's picture is Leo's (2026-12-27 「魂之盤用這張圖 … 框框中間像素字寫魂之盤」);
# the sign's words are part of the picture, so 繁中 has one of its own.
ART, ART_TW = "soul", "soul_tw"
SIGNS = {"Soul-Wager": "soul_en", "死魂の盤": "soul_ja", "사혼의 판": "soul_ko"}


def _keys():
    from src.tasks import SoulWagerTask as task_file

    return task_file


class BoardTile(StageTile):
    """One board, drawn like a 塔洛斯 stage: its number and whether it is cleared.
    Leo 2026-12-27 「你寫最遠第幾關幹嘛 … 用戶不關心這個 他們只想拿完獎勵」."""

    STATES = {
        "done": ("check", "已通关"),
        "todo": ("", "还没通关"),
        "run": ("loader-circle", "正在打"),
        "unknown": ("", "还没看过"),
    }

    def __init__(self, board: int, name: str, parent=None):
        super().__init__(board, parent)
        self.name = name
        self.setAccessibleName(tf("第 {n} 盘", n=board))


class BoardHero(Hero):
    """The banner; its drawing stops above the line of words along its foot."""

    def paint_ground(self, painter, box) -> None:
        painter.fillRect(box, theme.color("hero"))
        painter.save()
        painter.setClipRect(QRectF(box.left(), box.top(), box.width(), float(self.top.height())))
        hero_art.paint(painter, box, self._art)
        painter.restore()


class SoulWagerPage(Page):
    interval = 1500

    def __init__(self, parent=None):
        super().__init__("shellSoulWager", TITLE, "", parent)
        keys = _keys()
        self._stamp = None
        self._cleared: dict[int, bool] = {}
        traditional = t("魂之盘") != "魂之盘" and "盤" in t("魂之盘")
        self.hero = self.set_hero(
            BoardHero("盘，打到通关", SIGNS.get(t(TITLE), ART_TW if traditional else ART), TALL)
        )
        self.hero.add_chip(ChipButton("不消耗体力和钻石", "shield", hint=HOW))
        self.all_boards = self.hero.add_chip(
            ChipButton("照顺序打还没通关的", "list-checks", on_click=self._pick_all)
        )
        self.now = self.hero.add_chip(ChipButton("", "info"))
        self.start_box = self.hero.set_start(StartBox("开始打", self._pressed, self._pressed))
        self.start_button = self.start_box.button

        # His words stand in the banner itself, not as a box between the cards
        # (「中間的提醒 插在中間 毫無美感」).
        strip = self.hero.add_strip((24, 4, 24, 16))
        row = hbox(None, (0, 0, 0, 0), 10)
        row.addWidget(IconLabel("roulette", 20, "primary"), 0, Qt.AlignVCenter)
        self.luck = Text(LUCK, "h3", wrap=True)
        row.addWidget(self.luck, 1)
        strip.addLayout(row)

        cards = QWidget()
        self.sides = sides = hbox(cards, (0, 0, 0, 0), 0)
        self.cards = cards
        cards.installEventFilter(self)
        left = Card()
        column = vbox(left, (20, 16, 20, 12), 10)
        column.addWidget(Heading("list-checks", "打哪几盘", PICK))
        boards = list(season()["boards"].items())
        self.boards, grid = grid_container(84, 0, len(boards))
        self.tiles: dict[int, BoardTile] = {}
        for number, (name, one) in enumerate(boards, start=1):
            tile = BoardTile(number, one.get("tw", name) if traditional else name)
            tile.clicked.connect(lambda _on=False, number=number: self._pick(number))
            self.tiles[number] = tile
            grid.addWidget(tile)
        column.addWidget(self.boards)
        column.addStretch(1)

        right = Card()
        column = vbox(right, (20, 16, 20, 12), 6)
        column.addWidget(Heading("skull", "怎么打", HOW))
        self.runs = Stepper()
        self.runs.setRange(1, MOST_RUNS)
        self.runs.valueChanged.connect(lambda value: self._save(keys.RUNS_KEY, int(value)))
        hint = t("挑战次数用完就重新打这一盘，打满这个局数还没通关就停。")
        column.addWidget(OptionRow(keys.RUNS_KEY, self.runs, hint, unit="局"))
        self.again = SwitchRow(
            keys.AGAIN_KEY,
            lambda: bool((self._config() or {}).get(keys.AGAIN_KEY)),
            lambda on: self._save(keys.AGAIN_KEY, on),
            t(keys.AGAIN_HINT),
        )
        column.addWidget(self.again)
        # Leo 2026-12-27 「這介面可以了 然後右邊再加上買道具」「讓用戶選擇要不要開啟」.
        self.shop = SwitchRow(
            keys.SHOP_KEY,
            lambda: bool((self._config() or {}).get(keys.SHOP_KEY)),
            self._shop_switched,
            t(keys.SHOP_HINT),
            line=False,
        )
        column.addWidget(self.shop)
        self.wares = QWidget()
        ticks = QGridLayout(self.wares)
        ticks.setContentsMargins(2, 0, 0, 6)
        ticks.setHorizontalSpacing(14)
        ticks.setVerticalSpacing(8)
        self.ticks: dict[str, CheckBox] = {}
        for index, one in enumerate(token_shop.wares()):
            name = one["name"]
            tick = CheckBox(name)
            if traditional:  # the 繁中 game's own word, not a conversion of the 简中 one
                tick.setText(one["tw"])
            tick.toggled.connect(lambda _on=False: self._wares_ticked())
            attach_hint(tick, tf("{price} 筹码一次，最多 {limit} 次", **one))
            self.ticks[name] = tick
            ticks.addWidget(tick, index // 2, index % 2)
        ticks.setColumnStretch(2, 1)
        column.addWidget(self.wares)
        column.addStretch(1)
        sides.addWidget(left, 3)
        sides.addWidget(right, 2)
        self.body.addWidget(cards)
        self.body.addStretch(1)
        self._load()

    # ---- settings -------------------------------------------------------

    def task(self):
        return data.task_by_class_name(TASK)

    def _config(self):
        return getattr(self.task(), "config", None)

    def _save(self, key: str, value) -> None:
        config = self._config()
        if config is not None and config.get(key) != value:
            config[key] = value

    def _load(self) -> None:
        keys = _keys()
        config = self._config() or {}
        self.runs.setValue(int(config.get(keys.RUNS_KEY) or keys.DEFAULT_RUNS))
        wanted = config.get(keys.WARES_KEY)
        wanted = token_shop.names() if wanted is None else wanted
        for name, tick in self.ticks.items():
            tick.set_checked_quietly(name in wanted)
        self.wares.setVisible(bool(config.get(keys.SHOP_KEY)))
        self.refresh()

    def eventFilter(self, watched, event):
        # The cards' own width, whenever it changes: the page's resize comes
        # before the cards have theirs, and a window made small on another
        # page left them side by side at 678 px (4K clone 2026-12-27).
        if watched is getattr(self, "cards", None) and event.type() == QEvent.Resize:
            self._lay_cards()
        return super().eventFilter(watched, event)

    def showEvent(self, event):
        super().showEvent(event)
        self._lay_cards()

    def _lay_cards(self) -> None:
        """Side by side, or one under the other in a small window: there the
        five boards went onto two rows and 「每盘最多打几局」 stood one letter a
        line (4K clone 2026-12-27, the window at its smallest)."""
        wide = self.cards.width() >= SIDE_BY_SIDE
        way = QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom
        if self.sides.direction() != way:
            self.sides.setDirection(way)

    def _shop_switched(self, on: bool) -> None:
        self._save(_keys().SHOP_KEY, on)
        self.wares.setVisible(on)

    def _wares_ticked(self) -> None:
        wanted = [name for name, tick in self.ticks.items() if tick.isChecked()]
        self._save(_keys().WARES_KEY, wanted)

    def picked(self) -> int:
        """The one board to play; 0 = every board not cleared, in order."""
        keys = _keys()
        choice = (self._config() or {}).get(keys.BOARD_KEY, keys.NEXT_BOARD)
        return keys.BOARD_CHOICES.index(choice) if choice in keys.BOARD_CHOICES else 0

    def _pick(self, board: int) -> None:
        """A press on a board plays only that one; a press on it again, all."""
        keys = _keys()
        self._save(keys.BOARD_KEY, keys.BOARD_CHOICES[0 if self.picked() == board else board])
        self.refresh()

    def _pick_all(self) -> None:
        keys = _keys()
        self._save(keys.BOARD_KEY, keys.NEXT_BOARD)
        self.refresh()

    # ---- running --------------------------------------------------------

    def keep_page_on_start(self) -> bool:
        """How the fights go is on this page, so a start stays here."""
        return True

    def _pressed(self) -> None:
        task = self.task()
        if self.remote() is not None:
            clone_flow.log_remote_press("stop", "魂之盘页")
            clone_flow.remote_control("stop")
        elif self._running():
            actions.stop(task)
        elif task is not None and not self.start_box.in_clone():
            start_place.start(self.window(), task)
        elif task is not None and not clone_flow.busy_in_clone():
            start_place.start_in_clone(self.window(), task)
        self.refresh()

    def remote(self):
        """The run in the 桌面分身 (seen from outside), else None."""
        task = self.task()
        if task is None or data.busy():
            return None
        remote = clone_flow.remote_task()
        return remote if remote is not None and remote.name == task.name else None

    def _running(self) -> bool:
        """It plays, or waits for the login to be over and then plays."""
        task = self.task()
        return task is not None and (
            data.current_task() is task or getattr(task, "_start_after_login", False)
        )

    def _read_boards(self) -> None:
        try:
            stamp = run_state.BOARDS_FILE.stat().st_mtime_ns
        except OSError:
            stamp = None
        if stamp != self._stamp or stamp is None:
            self._stamp = stamp
            self._cleared = run_state.boards_cleared() if stamp is not None else {}

    def refresh(self) -> None:
        self._read_boards()
        task, remote = self.task(), self.remote()
        busy = self._running() or remote is not None
        info = getattr(remote if remote is not None else task, "info", None) or {}
        line = str(info.get("当前阶段" if busy else f"{TITLE}结果") or "")
        picked = self.picked()
        for board, tile in self.tiles.items():
            playing = busy and f"第 {board} 盘 " in line
            known = self._cleared.get(board)
            state = (
                "run" if playing else "unknown" if known is None else "done" if known else "todo"
            )
            tile.set_state(state, tile.name)
            tile.set_picked(picked in (0, board), not busy)
        self.hero.set_number(None if busy else len(self.tiles) if picked == 0 else 1)
        if remote is not None:
            self.hero.set_title("正在桌面分身里打")
        elif busy:
            self.hero.set_title("正在打魂之盘")
        else:
            self.hero.set_title("盘，打到通关")
        self.all_boards.setVisible(not busy and picked != 0)
        self.now.set_text(line)
        self.now.set_hint(line)
        self.now.setVisible(bool(line))
        self.runs.setEnabled(not busy)
        self.again.setEnabled(not busy)
        self.shop.setEnabled(not busy)
        self.wares.setEnabled(not busy)
        self.start_box.set_busy(busy)
        self.start_button.set_icon_name("square" if busy else "play")
        self.start_button.set_label("停止" if busy else "开始打")
        self.start_button.setEnabled(busy or (task is not None and actions.can_start()))
